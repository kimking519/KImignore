package com.kimignore.capture

import java.io.DataOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

/**
 * Zero-dependency multipart/form-data uploader targeting KimIgnore PC POST /api/v1/inbox.
 */
object SyncClient {

    fun upload(
        serverBaseUrl: String,
        lanToken: String,
        rawText: String,
        userNote: String,
        sourceBook: String,
        imageFile: File?
    ): Boolean {
        val cleanBase = serverBaseUrl.trim().trimEnd('/')
        if (cleanBase.isEmpty()) return false

        val boundary = "----KimIgnoreBoundary${UUID.randomUUID().toString().replace("-", "")}"
        val url = URL("$cleanBase/api/v1/inbox")
        val conn = (url.openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            doOutput = true
            connectTimeout = 5000
            readTimeout = 15000
            setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
            if (lanToken.isNotBlank()) {
                setRequestProperty("X-Kim-Token", lanToken.trim())
            }
        }

        return try {
            DataOutputStream(conn.outputStream).use { out ->
                fun writeField(name: String, value: String) {
                    if (value.isBlank()) return
                    out.writeBytes("--$boundary\r\n")
                    out.writeBytes("Content-Disposition: form-data; name=\"$name\"\r\n\r\n")
                    out.write(value.toByteArray(Charsets.UTF_8))
                    out.writeBytes("\r\n")
                }

                writeField("raw_text", rawText)
                writeField("user_note", userNote)
                writeField("source_book", sourceBook)

                if (imageFile != null && imageFile.exists()) {
                    out.writeBytes("--$boundary\r\n")
                    out.writeBytes(
                        "Content-Disposition: form-data; name=\"image\"; filename=\"${imageFile.name}\"\r\n"
                    )
                    out.writeBytes("Content-Type: image/png\r\n\r\n")
                    out.write(imageFile.readBytes())
                    out.writeBytes("\r\n")
                }

                out.writeBytes("--$boundary--\r\n")
                out.flush()
            }
            conn.responseCode in 200..299
        } catch (_: Exception) {
            false
        } finally {
            conn.disconnect()
        }
    }
}
