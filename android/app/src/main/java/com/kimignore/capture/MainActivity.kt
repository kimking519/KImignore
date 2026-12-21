package com.kimignore.capture

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import java.io.File
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var etRawText: EditText
    private lateinit var etUserNote: EditText
    private lateinit var etBook: EditText
    private lateinit var etServerUrl: EditText
    private lateinit var etToken: EditText
    private lateinit var ivPreview: ImageView
    private lateinit var tvStatus: TextView
    private lateinit var btnSyncQueue: Button
    private lateinit var btnSend: Button

    private lateinit var queue: OfflineQueue
    private val ioExecutor = Executors.newSingleThreadExecutor()
    private var selectedImageUri: Uri? = null

    private val pickImageLauncher =
        registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
            if (uri != null) {
                setPreviewUri(uri)
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        queue = OfflineQueue(this)
        etRawText = findViewById(R.id.etRawText)
        etUserNote = findViewById(R.id.etUserNote)
        etBook = findViewById(R.id.etBook)
        etServerUrl = findViewById(R.id.etServerUrl)
        etToken = findViewById(R.id.etToken)
        ivPreview = findViewById(R.id.ivPreview)
        tvStatus = findViewById(R.id.tvStatus)
        btnSyncQueue = findViewById(R.id.btnSyncQueue)
        btnSend = findViewById(R.id.btnSend)

        val prefs = getSharedPreferences("kimignore_prefs", MODE_PRIVATE)
        etServerUrl.setText(prefs.getString("server_url", "http://192.168.1.100:8765"))
        etToken.setText(prefs.getString("lan_token", ""))
        etBook.setText(prefs.getString("current_book", ""))

        findViewById<Button>(R.id.btnPickImage).setOnClickListener {
            pickImageLauncher.launch("image/*")
        }
        btnSend.setOnClickListener { handleSend() }
        btnSyncQueue.setOnClickListener { flushOfflineQueue() }

        refreshQueueBadge()
        handleIncomingIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIncomingIntent(intent)
    }

    private fun handleIncomingIntent(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        val type = intent.type ?: return
        if (type.startsWith("text/")) {
            val sharedText = intent.getStringExtra(Intent.EXTRA_TEXT)
            if (!sharedText.isNullOrBlank()) {
                etRawText.setText(sharedText)
            }
        } else if (type.startsWith("image/")) {
            val uri: Uri? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
            } else {
                @Suppress("DEPRECATION")
                intent.getParcelableExtra(Intent.EXTRA_STREAM)
            }
            if (uri != null) {
                setPreviewUri(uri)
            }
        }
    }

    private fun setPreviewUri(uri: Uri) {
        selectedImageUri = uri
        ivPreview.setImageURI(uri)
        ivPreview.visibility = View.VISIBLE
    }

    private fun savePrefs() {
        getSharedPreferences("kimignore_prefs", MODE_PRIVATE).edit()
            .putString("server_url", etServerUrl.text.toString().trim())
            .putString("lan_token", etToken.text.toString().trim())
            .putString("current_book", etBook.text.toString().trim())
            .apply()
    }

    private fun handleSend() {
        val rawText = etRawText.text.toString().trim()
        val userNote = etUserNote.text.toString().trim()
        val book = etBook.text.toString().trim()
        val imgUri = selectedImageUri
        if (rawText.isEmpty() && userNote.isEmpty() && imgUri == null) return

        savePrefs()
        val serverUrl = etServerUrl.text.toString().trim()
        val token = etToken.text.toString().trim()
        btnSend.isEnabled = false
        tvStatus.text = "正在投喂至电脑…"

        ioExecutor.execute {
            val imageBytes = imgUri?.let {
                try {
                    contentResolver.openInputStream(it)?.use { ins -> ins.readBytes() }
                } catch (_: Exception) {
                    null
                }
            }
            val tempFile = imageBytes?.let { bytes ->
                File.createTempFile("kim_", ".png", cacheDir).apply { writeBytes(bytes) }
            }

            val ok = SyncClient.upload(serverUrl, token, rawText, userNote, book, tempFile)
            tempFile?.delete()

            if (!ok) {
                queue.enqueue(rawText, userNote, book, imageBytes)
            }

            runOnUiThread {
                btnSend.isEnabled = true
                etRawText.setText("")
                etUserNote.setText("")
                selectedImageUri = null
                ivPreview.visibility = View.GONE
                refreshQueueBadge()
                tvStatus.text = if (ok) {
                    "✅ 已直达电脑端知识库，后台 AI 正在整编！"
                } else {
                    "📦 电脑暂未连通，已存入离线队列（回家连 Wi-Fi 点右上角一键同步）"
                }
            }
        }
    }

    private fun flushOfflineQueue() {
        savePrefs()
        val serverUrl = etServerUrl.text.toString().trim()
        val token = etToken.text.toString().trim()
        val items = queue.listPending()
        if (items.isEmpty()) {
            tvStatus.text = "当前没有待同步的离线碎片"
            return
        }

        btnSyncQueue.isEnabled = false
        tvStatus.text = "正在同步 ${items.size} 条离线碎片…"

        ioExecutor.execute {
            var synced = 0
            for (item in items) {
                val ok = SyncClient.upload(
                    serverUrl, token, item.rawText, item.userNote, item.sourceBook, item.imageFile
                )
                if (ok) {
                    queue.remove(item)
                    synced++
                }
            }
            val left = queue.count()
            runOnUiThread {
                btnSyncQueue.isEnabled = true
                refreshQueueBadge()
                tvStatus.text = if (left == 0) {
                    "🚀 已将 $synced 条离线碎片全部同步至电脑！"
                } else {
                    "已同步 $synced 条，仍有 $left 条待电脑上线"
                }
            }
        }
    }

    private fun refreshQueueBadge() {
        btnSyncQueue.text = "同步队列 (${queue.count()})"
    }
}
