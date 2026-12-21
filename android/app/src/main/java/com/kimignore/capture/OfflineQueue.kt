package com.kimignore.capture

import android.content.Context
import org.json.JSONObject
import java.io.File

data class PendingDrop(
    val id: String,
    val rawText: String,
    val userNote: String,
    val sourceBook: String,
    val imageFile: File?
)

/**
 * Local file-backed offline queue so mobile captures never fail when away from home Wi-Fi.
 */
class OfflineQueue(context: Context) {
    private val queueDir = File(context.filesDir, "offline_queue").apply { mkdirs() }

    fun enqueue(rawText: String, userNote: String, sourceBook: String, imageBytes: ByteArray?): String {
        val id = System.currentTimeMillis().toString()
        var imgName = ""
        if (imageBytes != null && imageBytes.isNotEmpty()) {
            imgName = "$id.png"
            File(queueDir, imgName).writeBytes(imageBytes)
        }
        val meta = JSONObject().apply {
            put("id", id)
            put("raw_text", rawText)
            put("user_note", userNote)
            put("source_book", sourceBook)
            put("image_name", imgName)
        }
        File(queueDir, "$id.json").writeText(meta.toString(), Charsets.UTF_8)
        return id
    }

    fun listPending(): List<PendingDrop> {
        val files = queueDir.listFiles { f -> f.extension == "json" }?.sortedBy { it.name } ?: return emptyList()
        return files.mapNotNull { jf ->
            try {
                val obj = JSONObject(jf.readText(Charsets.UTF_8))
                val imgName = obj.optString("image_name", "")
                val imgFile = if (imgName.isNotEmpty()) File(queueDir, imgName) else null
                PendingDrop(
                    id = obj.getString("id"),
                    rawText = obj.optString("raw_text", ""),
                    userNote = obj.optString("user_note", ""),
                    sourceBook = obj.optString("source_book", ""),
                    imageFile = imgFile
                )
            } catch (_: Exception) {
                null
            }
        }
    }

    fun remove(item: PendingDrop) {
        File(queueDir, "${item.id}.json").delete()
        item.imageFile?.delete()
    }

    fun count(): Int = listPending().size
}
