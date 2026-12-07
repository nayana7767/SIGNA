// Standalone DFRobot DFR1154 onboard speaker test.
// This is a separate test sketch. It does not replace or include the camera firmware.
// Arduino IDE dependency: ESP32-audioI2S by schreibfaul1.

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <Audio.h>

// Enter the same 2.4 GHz Wi-Fi network used by the laptop running SIGNA.
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// DFRobot DFR1154 official online audio example and board schematic mapping.
constexpr uint8_t I2S_BCLK = 45;
constexpr uint8_t I2S_LRCLK = 46;
constexpr uint8_t I2S_DOUT = 42;
constexpr uint16_t HTTP_PORT = 81;
constexpr uint8_t DEFAULT_VOLUME = 8;  // ESP32-audioI2S range: 0..21

Audio audio;
WebServer server(HTTP_PORT);
bool audioInitialized = false;
String wifiError;
String audioInitError;
String playbackError;
String playbackState = "idle";
String lastAudioInfo;
uint8_t outputVolume = DEFAULT_VOLUME;
uint32_t lastWiFiRetryMs = 0;

String jsonEscape(const String& input) {
  String output;
  output.reserve(input.length() + 8);
  for (size_t i = 0; i < input.length(); ++i) {
    const char c = input[i];
    if (c == '"' || c == '\\') output += '\\';
    if (c == '\n') output += "\\n";
    else if (c == '\r') output += "\\r";
    else output += c;
  }
  return output;
}

bool isPrivateIPv4Url(const String& url) {
  if (!url.startsWith("http://")) return false;
  const int hostStart = 7;
  int hostEnd = url.indexOf('/', hostStart);
  if (hostEnd < 0) hostEnd = url.length();
  String authority = url.substring(hostStart, hostEnd);
  const int colon = authority.indexOf(':');
  const String host = colon < 0 ? authority : authority.substring(0, colon);
  IPAddress address;
  if (!address.fromString(host)) return false;
  const uint8_t a = address[0], b = address[1];
  return a == 10 || (a == 172 && b >= 16 && b <= 31) ||
         (a == 192 && b == 168);
}

void audioInfo(Audio::msg_t message) {
  lastAudioInfo = String(message.s ? message.s : "audio") + ": " +
                  String(message.msg ? message.msg : "");
  Serial.println(lastAudioInfo);
  if (message.e == Audio::evt_eof) {
    playbackState = "stream ended; listen check required";
  } else if (message.e == Audio::evt_info) {
    String lower = String(message.msg ? message.msg : "");
    lower.toLowerCase();
    if (lower.indexOf("error") >= 0 || lower.indexOf("failed") >= 0 ||
        lower.indexOf("can't") >= 0 || lower.indexOf("cannot") >= 0) {
      playbackError = String(message.msg ? message.msg : "Audio stream error");
      playbackState = "error";
    }
  }
}

void sendStatus() {
  const bool wifiConnected = WiFi.status() == WL_CONNECTED;
  const String json = String("{\"wifi_connected\":") + (wifiConnected ? "true" : "false") +
    ",\"wifi_ip\":\"" + WiFi.localIP().toString() +
    "\",\"wifi_error\":\"" + jsonEscape(wifiError) +
    "\",\"audio_initialized\":" + (audioInitialized ? "true" : "false") +
    ",\"audio_init_error\":\"" + jsonEscape(audioInitError) +
    "\",\"playback_state\":\"" + jsonEscape(playbackState) +
    "\",\"playback_error\":\"" + jsonEscape(playbackError) +
    "\",\"audio_info\":\"" + jsonEscape(lastAudioInfo) +
    "\",\"volume\":" + String(outputVolume) +
    ",\"volume_max\":21,\"i2s\":{\"bclk\":45,\"lrclk\":46,\"dout\":42}}";
  server.send(200, "application/json", json);
}

void handlePlay() {
  if (WiFi.status() != WL_CONNECTED) {
    server.send(503, "application/json", "{\"ok\":false,\"error\":\"wifi_disconnected\"}");
    return;
  }
  if (!audioInitialized) {
    server.send(503, "application/json", "{\"ok\":false,\"error\":\"i2s_not_initialized\"}");
    return;
  }
  String url = server.arg("url");
  url.trim();
  if (url.length() < 12 || url.length() > 512 || !isPrivateIPv4Url(url)) {
    server.send(400, "application/json", "{\"ok\":false,\"error\":\"url_must_be_a_private_http_ipv4_url\"}");
    return;
  }
  playbackError = "";
  playbackState = "connecting to local test audio";
  audio.stopSong();
  if (!audio.connecttohost(url.c_str())) {
    playbackError = "ESP32-audioI2S could not start the URL stream";
    playbackState = "error";
    server.send(502, "application/json", "{\"ok\":false,\"error\":\"audio_url_start_failed\"}");
    return;
  }
  server.send(202, "application/json", "{\"ok\":true,\"state\":\"connecting\",\"note\":\"Listen at the speaker to confirm sound.\"}");
}

void handleStop() {
  audio.stopSong();
  playbackState = "stopped";
  playbackError = "";
  server.send(200, "application/json", "{\"ok\":true,\"state\":\"stopped\"}");
}

void handleVolume() {
  const int requested = server.arg("value").toInt();
  if (server.arg("value").isEmpty() || requested < 0 || requested > 21) {
    server.send(400, "application/json", "{\"ok\":false,\"error\":\"volume_must_be_0_to_21\"}");
    return;
  }
  outputVolume = static_cast<uint8_t>(requested);
  audio.setVolume(outputVolume);
  server.send(200, "application/json", String("{\"ok\":true,\"volume\":") + outputVolume + "}");
}

void handleRoot() {
  server.send(200, "text/html", R"HTML(<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>DFR1154 speaker test</title>
<style>body{font:16px system-ui;max-width:720px;margin:32px auto;padding:0 16px;background:#101827;color:#eef2ff}input,button{font:inherit;padding:12px;border-radius:8px;border:1px solid #56627a}input{width:96%;background:#182338;color:white}button{margin:8px 6px 8px 0;cursor:pointer;background:#e6bd91;color:#182338}pre{white-space:pre-wrap;background:#182338;padding:12px;border-radius:8px}small{color:#bdc7da}</style>
<h1>DFR1154 onboard speaker test</h1><p>Standalone audio test firmware · I²S GPIO 45 / 46 / 42</p>
<label>Laptop test WAV URL (private Wi-Fi IPv4 URL)</label><p><input id="url" placeholder="http://LAPTOP-IP:8765/audio/dfr1154-speaker-test.wav"></p>
<label>Volume (0–21): <span id="v">8</span></label><p><input id="vol" type="range" min="0" max="21" value="8"></p>
<button onclick="send('/api/audio/play',{url:$('url').value})">Play test audio</button><button onclick="send('/api/audio/stop',{})">Stop</button><button onclick="status()">Refresh status</button>
<p><small>The status endpoint cannot confirm audible sound; listen at the connected MX1.25 speaker.</small></p><pre id="out">Loading status…</pre>
<script>const $=id=>document.getElementById(id);$('vol').onchange=()=>{ $('v').textContent=$('vol').value;send('/api/audio/volume',{value:$('vol').value})};async function send(path,data){let r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams(data)});$('out').textContent=JSON.stringify(await r.json(),null,2);status()}async function status(){let r=await fetch('/api/audio/status',{cache:'no-store'});$('out').textContent=JSON.stringify(await r.json(),null,2)}status();</script></html>)HTML");
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\nSIGNA DFR1154 STANDALONE SPEAKER TEST");
  Serial.printf("I2S pins: BCLK=%u LRCLK/WS=%u DOUT=%u\n", I2S_BCLK, I2S_LRCLK, I2S_DOUT);
  Serial.printf("Connecting to Wi-Fi: %s\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  lastWiFiRetryMs = millis();
  Audio::audio_info_callback = audioInfo;
  audioInitialized = audio.setPinout(I2S_BCLK, I2S_LRCLK, I2S_DOUT);
  if (audioInitialized) {
    audio.setVolume(outputVolume);
    Serial.println("I2S initialization: ready");
  } else {
    audioInitError = "ESP32-audioI2S setPinout failed; check Arduino core and library versions";
    Serial.printf("I2S initialization: FAILED: %s\n", audioInitError.c_str());
  }
  server.on("/", HTTP_GET, handleRoot);
  server.on("/api/audio/status", HTTP_GET, sendStatus);
  server.on("/api/audio/play", HTTP_POST, handlePlay);
  server.on("/api/audio/stop", HTTP_POST, handleStop);
  server.on("/api/audio/volume", HTTP_POST, handleVolume);
  server.begin();
  Serial.printf("Speaker test HTTP listener: port %u\n", HTTP_PORT);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    if (wifiError.isEmpty()) wifiError = "Wi-Fi disconnected; reconnecting";
    if (millis() - lastWiFiRetryMs >= 10000) {
      lastWiFiRetryMs = millis();
      WiFi.reconnect();
    }
  } else if (!wifiError.isEmpty()) {
    wifiError = "";
    Serial.printf("Wi-Fi connected. DFR1154 test page: http://%s:%u/\n",
                  WiFi.localIP().toString().c_str(), HTTP_PORT);
  } else if (lastWiFiRetryMs && WiFi.localIP() != IPAddress(0, 0, 0, 0)) {
    static bool printedAddress = false;
    if (!printedAddress) {
      printedAddress = true;
      Serial.printf("Wi-Fi connected. DFR1154 test page: http://%s:%u/\n",
                    WiFi.localIP().toString().c_str(), HTTP_PORT);
    }
  }
  server.handleClient();
  audio.loop();
  delay(1);
}
