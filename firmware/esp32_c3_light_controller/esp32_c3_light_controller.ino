#include <Adafruit_NeoPixel.h>
#include <ArduinoJson.h>

// Change this pin if your addressable LED strip data line is wired elsewhere.
constexpr uint8_t LED_PIN = 8;
constexpr uint16_t DEFAULT_LED_COUNT = 30;
constexpr uint32_t SERIAL_BAUD = 115200;

struct SceneCommand {
  String scene = "idle";
  String effect = "off";
  uint32_t color = 0x000000;
  uint8_t brightness = 0;
  uint16_t ledCount = DEFAULT_LED_COUNT;
  uint16_t transitionMs = 700;
  bool power = false;
};

Adafruit_NeoPixel *strip = nullptr;
SceneCommand currentScene;
String inputBuffer;

uint32_t parseHexColor(String value) {
  value.trim();
  value.replace("#", "");
  if (value.length() != 6) {
    return 0x000000;
  }
  return strtoul(value.c_str(), nullptr, 16);
}

void ensureStrip(uint16_t ledCount) {
  if (strip != nullptr && strip->numPixels() == ledCount) {
    return;
  }
  if (strip != nullptr) {
    delete strip;
  }
  strip = new Adafruit_NeoPixel(ledCount, LED_PIN, NEO_GRB + NEO_KHZ800);
  strip->begin();
  strip->show();
}

void fillColor(uint32_t color, float scale = 1.0f) {
  if (strip == nullptr) {
    return;
  }
  uint8_t red = (uint8_t)(((color >> 16) & 0xFF) * scale);
  uint8_t green = (uint8_t)(((color >> 8) & 0xFF) * scale);
  uint8_t blue = (uint8_t)((color & 0xFF) * scale);
  uint32_t scaledColor = strip->Color(red, green, blue);
  for (uint16_t i = 0; i < strip->numPixels(); i++) {
    strip->setPixelColor(i, scaledColor);
  }
  strip->show();
}

void applySceneFrame() {
  ensureStrip(currentScene.ledCount);
  strip->setBrightness(map(currentScene.brightness, 0, 100, 0, 255));

  if (!currentScene.power || currentScene.effect == "off") {
    fillColor(0x000000);
    return;
  }

  if (currentScene.effect == "solid") {
    fillColor(currentScene.color);
    return;
  }

  if (currentScene.effect == "pulse") {
    const uint32_t cycleMs = max<uint16_t>(100, currentScene.transitionMs);
    const float phase = (millis() % cycleMs) / (float)cycleMs;
    const float wave = 0.15f + (0.85f * (0.5f + 0.5f * sinf(phase * TWO_PI)));
    fillColor(currentScene.color, wave);
    return;
  }

  if (currentScene.effect == "rainbow") {
    for (uint16_t i = 0; i < strip->numPixels(); i++) {
      const uint16_t hue = (uint16_t)((millis() / 8) + (i * 65535UL / max<uint16_t>(1, strip->numPixels())));
      strip->setPixelColor(i, strip->gamma32(strip->ColorHSV(hue)));
    }
    strip->show();
    return;
  }

  fillColor(currentScene.color);
}

void handleCommand(const String &line) {
  StaticJsonDocument<384> doc;
  DeserializationError error = deserializeJson(doc, line);
  if (error) {
    Serial.printf("{\"ok\":false,\"error\":\"%s\"}\n", error.c_str());
    return;
  }

  currentScene.scene = String((const char *)doc["scene"] | "idle");
  currentScene.effect = String((const char *)doc["effect"] | "off");
  currentScene.color = parseHexColor(String((const char *)doc["color"] | "#000000"));
  currentScene.power = doc["power"] | false;
  currentScene.brightness = constrain((int)(doc["brightness"] | 0), 0, 100);
  currentScene.ledCount = constrain((int)(doc["led_count"] | DEFAULT_LED_COUNT), 1, 300);
  currentScene.transitionMs = constrain((int)(doc["transition_ms"] | 700), 100, 5000);

  applySceneFrame();
  Serial.printf("{\"ok\":true,\"scene\":\"%s\"}\n", currentScene.scene.c_str());
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  ensureStrip(DEFAULT_LED_COUNT);
  currentScene.power = false;
  currentScene.effect = "off";
  applySceneFrame();
}

void loop() {
  while (Serial.available() > 0) {
    char incoming = (char)Serial.read();
    if (incoming == '\n') {
      handleCommand(inputBuffer);
      inputBuffer = "";
    } else if (incoming != '\r') {
      inputBuffer += incoming;
    }
  }

  if (currentScene.effect == "pulse" || currentScene.effect == "rainbow") {
    applySceneFrame();
    delay(16);
  } else {
    delay(25);
  }
}
