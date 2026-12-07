
#include <Arduino.h>
#include "esp_camera.h"
#include <WiFi.h>
#include <WebServer.h>
#include <ESP_I2S.h>
#include <esp_heap_caps.h>
#include <cstring>

// ======================================================
// 1. WIFI SETTINGS
// ======================================================

const char* ssid = "YOUR_WIFI_SSID";
const char* password = "YOUR_WIFI_PASSWORD";

// ======================================================
// 2. DFR1154 OV3660 CAMERA PINS
// ======================================================

constexpr int CAM_D0 = 16;
constexpr int CAM_D1 = 18;
constexpr int CAM_D2 = 21;
constexpr int CAM_D3 = 17;
constexpr int CAM_D4 = 14;
constexpr int CAM_D5 = 7;
constexpr int CAM_D6 = 6;
constexpr int CAM_D7 = 4;

constexpr int CAM_XCLK = 5;
constexpr int CAM_PCLK = 15;
constexpr int CAM_VSYNC = 1;
constexpr int CAM_HREF = 2;
constexpr int CAM_SDA = 8;
constexpr int CAM_SCL = 9;

constexpr int IR_LED = 47;

constexpr bool VERTICAL_FLIP = false;
constexpr bool HORIZONTAL_MIRROR = false;

// ======================================================
// 3. DFR1154 SPEAKER I2S PINS
// ======================================================

constexpr int I2S_BCLK = 45;
constexpr int I2S_WS   = 46;
constexpr int I2S_DOUT = 42;

constexpr uint32_t AUDIO_SAMPLE_RATE = 16000;

constexpr size_t MAX_SPEAKER_WAV_BYTES =
    2 * 1024 * 1024;

constexpr size_t MAX_MESSAGE_ID_LENGTH = 80;

// ======================================================
// 4. SERVERS
// ======================================================

WebServer server(80);
WiFiServer speakerServer(81);

I2SClass speakerI2S;

bool cameraReady = false;
bool speakerReady = false;

String lastSpeakerMessageId;

uint32_t lastWifiRetry = 0;

// ======================================================
// 5. FUNCTION DECLARATIONS
// ======================================================

bool initCamera();
bool initSpeaker();

void handleRoot();
void handleStatus();
void handleStream();

void speakerServerTask(void* parameter);

bool validMessageId(const String& id);
bool validateAndPlayWav(uint8_t* wav, size_t length);

void sendSpeakerResponse(
    WiFiClient& client,
    int status,
    const char* message
);
void sendSpeakerAck(
    WiFiClient& client,
    const String& messageId,
    bool played
);

// ======================================================
// 6. MESSAGE ID VALIDATION
// ======================================================

bool validMessageId(const String& id) {

  if (id.length() == 0 ||
      id.length() > MAX_MESSAGE_ID_LENGTH) {
    return false;
  }

  for (size_t i = 0; i < id.length(); i++) {

    char c = id[i];

    if (!(
      (c >= 'a' && c <= 'z') ||
      (c >= 'A' && c <= 'Z') ||
      (c >= '0' && c <= '9') ||
      c == '-' ||
      c == '_'
    )) {
      return false;
    }
  }

  return true;
}

// ======================================================
// 7. CAMERA INITIALIZATION
// ======================================================

bool initCamera() {

  camera_config_t config = {};

  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;

  config.pin_d0 = CAM_D0;
  config.pin_d1 = CAM_D1;
  config.pin_d2 = CAM_D2;
  config.pin_d3 = CAM_D3;
  config.pin_d4 = CAM_D4;
  config.pin_d5 = CAM_D5;
  config.pin_d6 = CAM_D6;
  config.pin_d7 = CAM_D7;

  config.pin_xclk = CAM_XCLK;
  config.pin_pclk = CAM_PCLK;
  config.pin_vsync = CAM_VSYNC;
  config.pin_href = CAM_HREF;

  config.pin_sccb_sda = CAM_SDA;
  config.pin_sccb_scl = CAM_SCL;

  config.pin_pwdn = -1;
  config.pin_reset = -1;

  config.xclk_freq_hz = 20000000;

  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_VGA;
  config.jpeg_quality = 12;

  config.fb_count = psramFound() ? 2 : 1;
  config.fb_location = psramFound()
      ? CAMERA_FB_IN_PSRAM
      : CAMERA_FB_IN_DRAM;

  config.grab_mode = CAMERA_GRAB_LATEST;

  esp_err_t result = esp_camera_init(&config);

  if (result != ESP_OK) {

    Serial.printf(
      "Camera initialization failed: 0x%x\n",
      result
    );

    return false;
  }

  sensor_t* sensor = esp_camera_sensor_get();

  if (sensor != nullptr) {
    sensor->set_vflip(sensor, VERTICAL_FLIP);
    sensor->set_hmirror(sensor, HORIZONTAL_MIRROR);
  }

  pinMode(IR_LED, OUTPUT);
  digitalWrite(IR_LED, LOW);

  Serial.println("Camera initialized successfully.");

  return true;
}

// ======================================================
// 8. SPEAKER INITIALIZATION
// ======================================================

bool initSpeaker() {

  speakerI2S.setPins(
    I2S_BCLK,
    I2S_WS,
    I2S_DOUT
  );

  bool result = speakerI2S.begin(
    I2S_MODE_STD,
    AUDIO_SAMPLE_RATE,
    I2S_DATA_BIT_WIDTH_16BIT,
    I2S_SLOT_MODE_MONO
  );

  if (!result) {

    Serial.println("Speaker I2S initialization failed.");

    return false;
  }

  Serial.println("Speaker initialized successfully.");

  return true;
}

// ======================================================
// 9. ROOT PAGE
// ======================================================

void handleRoot() {

  String page =
    "<html><body>"
    "<h2>SIGNA DFR1154 Camera</h2>"
    "<p>Camera: ";

  page += cameraReady ? "Ready" : "Not ready";

  page += "</p><p>Speaker: ";
  page += speakerReady ? "Ready" : "Not ready";

  page += "</p>"
          "<p><a href='/stream'>Open camera stream</a></p>"
          "<p><a href='/status'>Check status</a></p>"
          "</body></html>";

  server.send(200, "text/html", page);
}

// ======================================================
// 10. STATUS ENDPOINT
// ======================================================

void handleStatus() {

  String json = "{";

  json += "\"camera_ready\":";
  json += cameraReady ? "true" : "false";

  json += ",\"speaker_ready\":";
  json += speakerReady ? "true" : "false";

  json += ",\"wifi_connected\":";
  json += WiFi.status() == WL_CONNECTED
      ? "true"
      : "false";

  json += ",\"ip\":\"";
  json += WiFi.localIP().toString();
  json += "\"";

  json += "}";

  server.send(200, "application/json", json);
}

// ======================================================
// 11. CAMERA STREAM
// ======================================================

void handleStream() {

  if (!cameraReady) {
    server.send(503, "text/plain", "Camera unavailable");
    return;
  }

  WiFiClient client = server.client();

  client.setTimeout(10000);

  client.print(
    "HTTP/1.1 200 OK\r\n"
    "Content-Type: multipart/x-mixed-replace; boundary=frame\r\n"
    "Cache-Control: no-cache\r\n"
    "Access-Control-Allow-Origin: *\r\n"
    "Connection: close\r\n\r\n"
  );

  while (client.connected()) {

    camera_fb_t* fb = esp_camera_fb_get();

    if (!fb) {
      Serial.println("Camera frame capture failed.");
      delay(50);
      continue;
    }

    client.print("--frame\r\n");
    client.print("Content-Type: image/jpeg\r\n");
    client.print("Content-Length: ");
    client.print(fb->len);
    client.print("\r\n\r\n");

    size_t written = client.write(fb->buf, fb->len);

    client.print("\r\n");

    esp_camera_fb_return(fb);

    if (written == 0) {
      break;
    }

    delay(30);
  }

  client.stop();
}

// ======================================================
// 12. HTTP RESPONSE FOR SPEAKER SERVER
// ======================================================

void sendSpeakerResponse(
    WiFiClient& client,
    int status,
    const char* message
) {

  const char* statusText =
      status == 200 ? "OK" :
      status == 400 ? "Bad Request" :
      status == 409 ? "Conflict" :
      status == 413 ? "Payload Too Large" :
      status == 503 ? "Service Unavailable" :
      "Internal Server Error";

  client.print("HTTP/1.1 ");
  client.print(status);
  client.print(" ");
  client.print(statusText);
  client.print("\r\n");

  client.print("Content-Type: application/json\r\n");
  client.print("Access-Control-Allow-Origin: *\r\n");
  client.print("Connection: close\r\n\r\n");

  client.print("{\"message\":\"");
  client.print(message);
  client.print("\"}");
}

// This is the acknowledgement format required by web_app/speaker_output.py.
// The ID lets the laptop verify that this exact sentence reached the board.
void sendSpeakerAck(
    WiFiClient& client,
    const String& messageId,
    bool played
) {
  String body = "{\"ok\":true,\"played\":";
  body += played ? "true" : "false";
  body += ",\"message_id\":\"";
  body += messageId;
  body += "\"}";

  client.print("HTTP/1.1 200 OK\r\n");
  client.print("Content-Type: application/json\r\n");
  client.print("Content-Length: ");
  client.print(body.length());
  client.print("\r\nConnection: close\r\n\r\n");
  client.print(body);
}

// ======================================================
// 13. WAV LITTLE-ENDIAN HELPERS
// ======================================================

uint16_t readLE16(const uint8_t* p) {

  return (uint16_t)p[0] |
         ((uint16_t)p[1] << 8);
}

uint32_t readLE32(const uint8_t* p) {

  return (uint32_t)p[0] |
         ((uint32_t)p[1] << 8) |
         ((uint32_t)p[2] << 16) |
         ((uint32_t)p[3] << 24);
}

// ======================================================
// 14. WAV VALIDATION AND PLAYBACK
// ======================================================

bool validateAndPlayWav(
    uint8_t* wav,
    size_t length
) {

  if (length < 44) {
    Serial.println("WAV too short.");
    return false;
  }

  if (memcmp(wav, "RIFF", 4) != 0 ||
      memcmp(wav + 8, "WAVE", 4) != 0) {

    Serial.println("Invalid WAV header.");
    return false;
  }

  bool formatFound = false;
  bool dataFound = false;

  uint16_t audioFormat = 0;
  uint16_t channels = 0;
  uint16_t bitsPerSample = 0;

  uint32_t sampleRate = 0;

  size_t dataOffset = 0;
  size_t dataLength = 0;

  size_t offset = 12;

  while (offset + 8 <= length) {

    const uint8_t* chunk = wav + offset;

    uint32_t chunkSize = readLE32(chunk + 4);

    size_t payload = offset + 8;

    if (chunkSize > length - payload) {
      Serial.println("Invalid WAV chunk size.");
      return false;
    }

    if (memcmp(chunk, "fmt ", 4) == 0) {

      if (chunkSize < 16) {
        return false;
      }

      audioFormat = readLE16(wav + payload);
      channels = readLE16(wav + payload + 2);
      sampleRate = readLE32(wav + payload + 4);
      bitsPerSample = readLE16(wav + payload + 14);

      formatFound = true;
    }

    if (memcmp(chunk, "data", 4) == 0) {

      dataOffset = payload;
      dataLength = chunkSize;

      dataFound = true;
    }

    size_t next = payload + chunkSize;

    if (chunkSize & 1) {
      next++;
    }

    if (next <= offset || next > length) {
      break;
    }

    offset = next;
  }

  if (!formatFound || !dataFound) {
    Serial.println("Missing WAV fmt or data chunk.");
    return false;
  }

  if (audioFormat != 1 ||
      channels != 1 ||
      sampleRate != AUDIO_SAMPLE_RATE ||
      bitsPerSample != 16) {

    Serial.println("Unsupported WAV format.");

    Serial.println(
      "Required: PCM, 16000 Hz, mono, 16-bit."
    );

    return false;
  }

  if (dataLength == 0 ||
      dataLength > length - dataOffset ||
      (dataLength & 1)) {

    Serial.println("Invalid WAV audio data.");
    return false;
  }

  Serial.println("Playing received WAV...");

  size_t position = 0;

  while (position < dataLength) {

    size_t amount = dataLength - position;

    if (amount > 2048) {
      amount = 2048;
    }

    size_t written = speakerI2S.write(
      wav + dataOffset + position,
      amount
    );

    if (written == 0) {
      Serial.println("I2S playback write failed.");
      return false;
    }

    position += written;
  }

  Serial.println("Speaker playback completed.");

  return true;
}

// ======================================================
// 15. SPEAKER HTTP SERVER
// ======================================================

void speakerServerTask(void* parameter) {

  for (;;) {

    WiFiClient client = speakerServer.available();

    if (!client) {
      vTaskDelay(pdMS_TO_TICKS(10));
      continue;
    }

    client.setTimeout(15000);

    String requestLine = client.readStringUntil('\n');
    requestLine.trim();

    Serial.print("Speaker request: ");
    Serial.println(requestLine);

    bool isPut = requestLine.startsWith("PUT ");
    bool isOptions = requestLine.startsWith("OPTIONS ");
    bool correctPath =
        requestLine.startsWith("PUT /api/speaker/wav ");

    if (isOptions) {

      client.print(
        "HTTP/1.1 204 No Content\r\n"
        "Access-Control-Allow-Origin: *\r\n"
        "Access-Control-Allow-Methods: PUT, OPTIONS\r\n"
        "Access-Control-Allow-Headers: Content-Type, X-SIGNA-Message-Id\r\n"
        "Connection: close\r\n\r\n"
      );

      client.stop();
      continue;
    }

    if (!isPut || !correctPath) {

      sendSpeakerResponse(
        client,
        400,
        "Expected PUT /api/speaker/wav"
      );

      client.stop();
      continue;
    }

    size_t contentLength = 0;
    String messageId;
    bool headerValid = true;

    while (client.connected()) {

      String header = client.readStringUntil('\n');
      header.trim();

      if (header.length() == 0) {
        break;
      }

      String lower = header;
      lower.toLowerCase();

      if (lower.startsWith("content-length:")) {

        contentLength =
            (size_t)header.substring(15).toInt();
      }

      if (lower.startsWith("x-signa-message-id:")) {

        messageId =
            header.substring(19);

        messageId.trim();
      }
    }

    if (!headerValid ||
        contentLength < 44 ||
        contentLength > MAX_SPEAKER_WAV_BYTES) {

      sendSpeakerResponse(
        client,
        413,
        "Invalid WAV content length"
      );

      client.stop();
      continue;
    }

    if (!validMessageId(messageId)) {

      sendSpeakerResponse(
        client,
        400,
        "Invalid message ID"
      );

      client.stop();
      continue;
    }

    if (messageId == lastSpeakerMessageId) {

      sendSpeakerAck(client, messageId, false);

      client.stop();
      continue;
    }

    if (!speakerReady) {

      sendSpeakerResponse(
        client,
        503,
        "Speaker not ready"
      );

      client.stop();
      continue;
    }

    uint8_t* wavBuffer =
        (uint8_t*)heap_caps_malloc(
          contentLength,
          MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT
        );

    if (!wavBuffer) {

      sendSpeakerResponse(
        client,
        503,
        "Not enough PSRAM for WAV"
      );

      client.stop();
      continue;
    }

    size_t received = 0;

    while (received < contentLength &&
           client.connected()) {

      size_t remaining = contentLength - received;

      size_t chunk = remaining;

      if (chunk > 1024) {
        chunk = 1024;
      }

      size_t count = client.readBytes(
        (char*)(wavBuffer + received),
        chunk
      );

      if (count == 0) {
        break;
      }

      received += count;
    }

    if (received != contentLength) {

      heap_caps_free(wavBuffer);

      sendSpeakerResponse(
        client,
        400,
        "Incomplete WAV upload"
      );

      client.stop();
      continue;
    }

    bool played = validateAndPlayWav(
      wavBuffer,
      contentLength
    );

    heap_caps_free(wavBuffer);

    if (played) {

      lastSpeakerMessageId = messageId;

      sendSpeakerAck(client, messageId, true);

    } else {

      sendSpeakerResponse(
        client,
        400,
        "Invalid WAV or playback failed"
      );
    }

    client.stop();
  }
}

// ======================================================
// 16. SETUP
// ======================================================

void setup() {

  Serial.begin(115200);

  delay(1000);

  Serial.println();
  Serial.println("================================");
  Serial.println("SIGNA DFR1154 INITIALIZATION");
  Serial.println("================================");

  Serial.printf(
    "PSRAM detected: %s\n",
    psramFound() ? "YES" : "NO"
  );

  // Wi-Fi

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);

  WiFi.begin(ssid, password);

  Serial.print("Connecting to Wi-Fi");

  uint32_t start = millis();

  while (WiFi.status() != WL_CONNECTED &&
         millis() - start < 20000) {

    delay(500);
    Serial.print(".");
  }

  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {

    Serial.println("Wi-Fi connected.");

    Serial.print("Camera IP: ");
    Serial.println(WiFi.localIP());

  } else {

    Serial.println("Wi-Fi connection failed.");
  }

  // Camera

  cameraReady = initCamera();

  // Speaker

  speakerReady = initSpeaker();

  // Camera server routes

  server.on("/", HTTP_GET, handleRoot);

  server.on("/status", HTTP_GET, handleStatus);

  server.on("/stream", HTTP_GET, handleStream);

  server.begin();

  Serial.println("Camera HTTP server started on port 80.");

  // Speaker server runs independently

  speakerServer.begin();

  BaseType_t speakerTaskCreated = xTaskCreatePinnedToCore(
    speakerServerTask,
    "SpeakerServer",
    8192,
    nullptr,
    1,
    nullptr,
    0
  );

  if (speakerTaskCreated == pdPASS) {
    Serial.println("Speaker HTTP server started on port 81.");
  } else {
    Serial.println("ERROR: Speaker HTTP task could not start.");
  }

  Serial.println("--------------------------------");

  if (WiFi.status() == WL_CONNECTED) {

    Serial.print("Camera page: http://");
    Serial.println(WiFi.localIP());

    Serial.print("Camera stream: http://");
    Serial.print(WiFi.localIP());
    Serial.println("/stream");

    Serial.print("Speaker endpoint: http://");
    Serial.print(WiFi.localIP());
    Serial.println(":81/api/speaker/wav");
  }

  Serial.println("--------------------------------");
}

// ======================================================
// 17. MAIN LOOP
// ======================================================

void loop() {

  server.handleClient();

  if (WiFi.status() != WL_CONNECTED) {

    if (millis() - lastWifiRetry > 10000) {

      lastWifiRetry = millis();

      Serial.println("Wi-Fi disconnected. Reconnecting...");

      WiFi.reconnect();
    }
  }

  delay(2);
}
