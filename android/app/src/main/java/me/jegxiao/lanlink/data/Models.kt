package me.jegxiao.lanlink.data

data class Settings(
    val host: String = "",
    val port: Int = 8765,
    val token: String = "",
    val pcName: String = "",
    val deviceId: String = "",
    val deviceName: String = "Android",
    val autoAccept: Boolean = true,
    val saveTreeUri: String = "",
    val enabled: Boolean = true,
) {
    val paired: Boolean get() = host.isNotBlank() && token.isNotBlank()
}

data class ClipItem(
    val text: String,
    val origin: String,
    val ts: Long,
)

data class TransferItem(
    val key: String,
    val name: String,
    val size: Long,
    val progress: Int,
    val direction: String,
    val status: String,
)

data class FileOffer(
    val id: String,
    val name: String,
    val size: Long,
)

data class Pairing(
    val host: String,
    val port: Int,
    val token: String = "",
    val name: String = "",
    val code: String = "",
)