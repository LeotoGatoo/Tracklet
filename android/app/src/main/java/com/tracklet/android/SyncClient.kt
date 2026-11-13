package com.tracklet.android

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.Proxy
import java.net.SocketTimeoutException
import java.net.URL

data class FoundComputer(val host: String, val port: Int, val name: String)

data class PairResult(val token: String, val deviceName: String)

class SyncException(message: String, val status: Int = 0) : IOException(message)

object SyncClient {

    const val DEFAULT_PORT = 8766
    private const val DISCOVER_REQUEST = "TRACKLET_DISCOVER"

    // Широковещательный запрос в локальную сеть; компьютер с Tracklet отвечает на адрес отправителя.
    fun discover(timeoutMs: Int = 2000): List<FoundComputer> {
        val found = LinkedHashMap<String, FoundComputer>()
        DatagramSocket().use { socket ->
            socket.broadcast = true
            socket.soTimeout = timeoutMs
            val request = DISCOVER_REQUEST.toByteArray()
            val broadcast = InetAddress.getByName("255.255.255.255")
            socket.send(DatagramPacket(request, request.size, broadcast, DEFAULT_PORT))

            val buffer = ByteArray(1024)
            while (true) {
                val packet = DatagramPacket(buffer, buffer.size)
                try {
                    socket.receive(packet)
                } catch (e: SocketTimeoutException) {
                    break
                }
                val reply = runCatching { JSONObject(String(packet.data, 0, packet.length)) }.getOrNull() ?: continue
                if (reply.optString("service") != "tracklet") continue
                val host = packet.address.hostAddress ?: continue
                found[host] = FoundComputer(host, reply.optInt("port", DEFAULT_PORT), reply.optString("name"))
            }
        }
        return found.values.toList()
    }

    fun pair(host: String, port: Int, code: String, name: String, clientId: String): PairResult {
        val body = JSONObject().put("code", code).put("name", name).put("client_id", clientId)
        val reply = parse(request("POST", host, port, "/sync/pair", null, body))
        return PairResult(reply.getString("token"), reply.getString("name"))
    }

    // возвращает пакеты, значков которых у компьютера ещё нет
    fun sendUsage(host: String, port: Int, token: String, hours: Map<Long, List<AppUsage>>): List<String> {
        val list = JSONArray()
        for ((hourStart, apps) in hours) {
            val appList = JSONArray()
            for (app in apps) {
                appList.put(
                    JSONObject()
                        .put("package", app.packageName)
                        .put("label", app.label)
                        .put("seconds", app.millis / 1000)
                )
            }
            list.put(JSONObject().put("start", hourStart / 1000).put("apps", appList))
        }
        val reply = parse(request("POST", host, port, "/sync/usage", token, JSONObject().put("hours", list)))
        val missing = reply.optJSONArray("missing_icons") ?: return emptyList()
        return List(missing.length()) { missing.getString(it) }
    }

    fun sendIcons(host: String, port: Int, token: String, icons: Map<String, String>) {
        val body = JSONObject()
        for ((pkg, png) in icons) body.put(pkg, png)
        request("POST", host, port, "/sync/icons", token, JSONObject().put("icons", body))
    }

    // категории, правила для приложений и цели для телефона — для проверки целей на самом телефоне
    fun fetchConfig(host: String, port: Int, token: String): String {
        val text = request("GET", host, port, "/sync/config", token, null)
        parse(text)
        return text
    }

    // Вместо компьютера может ответить что-то другое — например, страница входа в гостевой Wi-Fi.
    private fun parse(text: String): JSONObject = try {
        JSONObject(text)
    } catch (e: JSONException) {
        throw SyncException("По этому адресу отвечает не Tracklet")
    }

    private fun request(method: String, host: String, port: Int, path: String, token: String?, body: JSONObject?): String {
        // Компьютер в своей сети — всегда напрямую: через системный прокси статистика ушла бы чужому серверу.
        val connection = URL("http", host, port, path).openConnection(Proxy.NO_PROXY) as HttpURLConnection
        try {
            connection.requestMethod = method
            connection.connectTimeout = 3000
            connection.readTimeout = 10000
            if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val status = connection.responseCode
            if (status !in 200..299) {
                val message = when (status) {
                    401 -> "Компьютер не узнаёт это устройство"
                    403 -> "Неверный или устаревший код"
                    else -> "Ошибка компьютера: $status"
                }
                throw SyncException(message, status)
            }
            return connection.inputStream.bufferedReader().use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }
}
