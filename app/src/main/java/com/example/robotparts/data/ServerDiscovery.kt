package com.example.robotparts.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket

class ServerDiscovery(
    private val api: RobotApiClient = RobotApiClient(),
) {
    /**
     * Automatically finds the RobotParts PC app on ANY router or local network:
     * 1. Tries the last known working URL (works for local IP or Cloudflare tunnel).
     * 2. Sends UDP discovery broadcast on port 8001 + probes Hotspot / USB / Emulator.
     * 3. Scans the phone's current Wi-Fi /24 subnet (.1..254) on port 8000 in parallel (~1.5s),
     *    so it works on any home/store router even if UDP broadcast is blocked.
     */
    suspend fun autoDiscover(lastKnownUrl: String): Pair<String, HealthStatus>? =
        withContext(Dispatchers.IO) {
            // 1. Fast check on last known URL first
            if (lastKnownUrl.isNotBlank()) {
                val lastHealth = api.checkHealth(lastKnownUrl)
                if (lastHealth.isConnected) {
                    return@withContext lastKnownUrl to lastHealth
                }
            }

            // 2. UDP discovery + common direct endpoints
            val udpUrls = discoverViaUdp(timeoutMs = 1800)
            val quickCandidates = linkedSetOf<String>().apply {
                addAll(udpUrls)
                add("http://192.168.137.1:8000") // Windows Mobile Hotspot
                add("http://127.0.0.1:8000")     // USB adb reverse
                add("http://10.0.2.2:8000")      // Android Emulator
                remove(lastKnownUrl)
            }

            val quickResult = probeCandidates(quickCandidates)
            if (quickResult != null) {
                return@withContext quickResult
            }

            // 3. Smart /24 subnet scan on whatever router the phone is connected to
            val openHosts = scanLocalSubnetsForPort(API_PORT)
            if (openHosts.isNotEmpty()) {
                val subnetUrls = openHosts.map { "http://$it:$API_PORT" }.toSet()
                val subnetResult = probeCandidates(subnetUrls)
                if (subnetResult != null) {
                    return@withContext subnetResult
                }
            }

            null
        }

    private suspend fun probeCandidates(urls: Set<String>): Pair<String, HealthStatus>? =
        coroutineScope {
            urls.map { url ->
                async { url to api.checkHealth(url) }
            }.awaitAll().firstOrNull { it.second.isConnected }
        }

    private fun getPhoneLocalSubnetPrefixes(): List<String> {
        val prefixes = linkedSetOf<String>()
        try {
            val interfaces = NetworkInterface.getNetworkInterfaces() ?: return emptyList()
            while (interfaces.hasMoreElements()) {
                val iface = interfaces.nextElement()
                if (!iface.isUp || iface.isLoopback) continue
                val addrs = iface.inetAddresses
                while (addrs.hasMoreElements()) {
                    val addr = addrs.nextElement()
                    if (addr is Inet4Address && !addr.isLoopbackAddress && addr.isSiteLocalAddress) {
                        val ip = addr.hostAddress ?: continue
                        val parts = ip.split(".")
                        if (parts.size == 4) {
                            prefixes.add("${parts[0]}.${parts[1]}.${parts[2]}.")
                        }
                    }
                }
            }
        } catch (_: Exception) {
            // Ignore interface enumeration issues
        }
        return prefixes.toList()
    }

    private suspend fun scanLocalSubnetsForPort(port: Int): List<String> = coroutineScope {
        val prefixes = getPhoneLocalSubnetPrefixes()
        if (prefixes.isEmpty()) return@coroutineScope emptyList()

        val semaphore = Semaphore(64)
        val targets = prefixes.flatMap { prefix -> (1..254).map { host -> "$prefix$host" } }

        targets.map { ip ->
            async(Dispatchers.IO) {
                semaphore.withPermit {
                    if (isTcpPortOpen(ip, port, timeoutMs = 450)) ip else null
                }
            }
        }.awaitAll().filterNotNull()
    }

    private fun isTcpPortOpen(ip: String, port: Int, timeoutMs: Int): Boolean {
        return try {
            Socket().use { socket ->
                socket.connect(InetSocketAddress(ip, port), timeoutMs)
                true
            }
        } catch (_: Exception) {
            false
        }
    }

    private fun discoverViaUdp(timeoutMs: Int): List<String> {
        val found = linkedSetOf<String>()
        var socket: DatagramSocket? = null
        try {
            socket = DatagramSocket().apply {
                broadcast = true
                soTimeout = 500
            }
            val payload = DISCOVERY_MAGIC.toByteArray(Charsets.UTF_8)
            val broadcastAddr = InetAddress.getByName("255.255.255.255")
            val sendPacket = DatagramPacket(payload, payload.size, broadcastAddr, DISCOVERY_PORT)

            val deadline = System.currentTimeMillis() + timeoutMs
            val buf = ByteArray(1024)
            socket.send(sendPacket)

            while (System.currentTimeMillis() < deadline && found.isEmpty()) {
                try {
                    val recvPacket = DatagramPacket(buf, buf.size)
                    socket.receive(recvPacket)
                    val text = String(recvPacket.data, 0, recvPacket.length, Charsets.UTF_8)
                    val json = JSONObject(text)
                    if (json.optString("service") == "robotparts") {
                        val senderIp = recvPacket.address?.hostAddress
                        val port = json.optInt("port", API_PORT)
                        if (!senderIp.isNullOrBlank()) {
                            found.add("http://$senderIp:$port")
                        }
                        val urls = json.optJSONArray("urls")
                        if (urls != null) {
                            for (i in 0 until urls.length()) {
                                val u = urls.optString(i)
                                if (u.isNotBlank()) found.add(u)
                            }
                        }
                    }
                } catch (_: Exception) {
                    // Wait until deadline
                }
            }
        } catch (_: Exception) {
            // Ignore UDP errors on restricted networks
        } finally {
            socket?.close()
        }
        return found.toList()
    }

    companion object {
        private const val API_PORT = 8000
        private const val DISCOVERY_PORT = 8001
        private const val DISCOVERY_MAGIC = "ROBOTPARTS_DISCOVER"
    }
}
