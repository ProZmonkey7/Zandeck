#include <Arduino.h>
#include <ArduinoJson.h>
#include <cmath>
#include <strings.h>
#if defined(ZANDECK_BOARD_RP2040)
  #include <EEPROM.h>
#else
  #include <Preferences.h>
#endif
#include "board_pins.h"
#include "pad_ui.h"

// Zandeck Macro Pad Firmware
// - Boards:  ESP32-WROOM-32, ESP32-S2, ESP32-S3, Waveshare RP2040-Zero
// - Display: 3.5" 480x320 SPI ILI9488 + XPT2046 Resistive Touch
// - Protocol: Newline-delimited JSON over USB Serial @ 460800 baud

static ZandeckDisplay tft;
static LGFX_Sprite    tileSprite(&tft);
#if defined(ZANDECK_BOARD_RP2040)
struct SavedConfig {
  uint32_t magic;
  uint8_t  rot;
  uint8_t  hasCal;
  uint8_t  driverId;
  uint8_t  invertColors;
  uint16_t calData[8];
};
static constexpr uint32_t SAVED_MAGIC = 0x5A444333; // "ZDC3"
static SavedConfig savedCfg = { SAVED_MAGIC, 1, 0, DRV_ILI9488, 0, {0} };
#else
static Preferences    prefs;
static uint8_t        savedHasCal = 0;
static uint16_t       savedCalData[8] = {0};
#endif

static ThemeColors theme;
static IconCache   iconCache;
static SlotState   slots[MAX_SLOT_COUNT];
static bool        slotPendingDraw[MAX_SLOT_COUNT] = {false};
static bool        inSyncBatch    = false;
static uint8_t     screenRotation = 1; // 1 = landscape, 3 = flipped 180°
static uint8_t     displayDriver  = DRV_ILI9488;
static bool        invertColors   = false;
static bool        hasSyncedOnce  = false;
static uint32_t    lastHostRxMs   = 0;
static constexpr uint32_t HOST_TIMEOUT_MS = 6500;

// Touch tracking state
static int      activeTouchSlot = -1;
static uint32_t lastTouchPollMs = 0;
static uint32_t lastReleaseMs   = 0;

// Reusable serial line & base64 decode buffers (handles base64 JPEG tiles cleanly)
static constexpr size_t RX_BUF_SIZE = 12288;
static char    rxBuf[RX_BUF_SIZE];
static size_t  rxLen = 0;
static uint8_t decodeScratch[MAX_SLOT_JPG];

static bool isSlotHashActive(const char* h) {
  if (!h || !h[0]) return false;
  for (int i = 0; i < SLOT_COUNT; i++) {
    if (slots[i].active && slots[i].imgHash[0] && strcmp(slots[i].imgHash, h) == 0) {
      return true;
    }
  }
  return false;
}

static void refreshSlotImagePtr(SlotState& s) {
  if (!s.imgHash[0]) {
    s.jpgData = nullptr;
    s.jpgLen = 0;
    return;
  }
  IconCacheEntry* hit = iconCache.find(s.imgHash);
  if (hit) {
    s.jpgData = hit->data;
    s.jpgLen  = hit->len;
    s.imgSize = hit->imgSize;
    s.isCover = hit->isCover;
  } else {
    s.jpgData = nullptr;
    s.jpgLen  = 0;
  }
}

static void sendReadyPacket() {
  Serial.printf(
    "{\"t\":\"ready\",\"board\":\"%s\",\"drv\":\"%s\",\"inv\":%d,\"ver\":\"%s\",\"w\":%d,\"h\":%d,\"rot\":%d,\"cache\":%d}\n",
    ZANDECK_BOARD_NAME, tft.driverName(), invertColors ? 1 : 0, ZANDECK_FW_VERSION, SCREEN_W, SCREEN_H, (int)screenRotation, ICON_CACHE_CAP
  );
}

static void applyBrightness(uint8_t pct, bool force = false) {
  uint8_t clamped = constrain(pct, (uint8_t)15, (uint8_t)100);
  if (!force && clamped == theme.brightness) return;
  theme.brightness = clamped;
  // Perceptual gamma 2.4 curve so 35% looks visibly dim and 100% is full brightness
  float norm = (float)(clamped - 15) / 85.0f;
  int pwmVal = (int)roundf(6.0f + 249.0f * powf(norm, 2.4f));
  uint8_t pwm = (uint8_t)constrain(pwmVal, 6, 255);
  tft.setBrightness(pwm);
}

static void showWaitingForApp() {
  hasSyncedOnce = false;
  inSyncBatch = false;
  activeTouchSlot = -1;
  lastHostRxMs = 0;
  for (int i = 0; i < SLOT_COUNT; i++) {
    slots[i].pressed = false;
    slotPendingDraw[i] = false;
  }
  tft.startWrite();
  drawSplashScreen(tft, theme, "Waiting for Zandeck desktop app...");
  tft.endWrite();
}

static void redrawFullUI() {
  tft.startWrite();
  if (hasSyncedOnce) {
    drawFrameBackground(tft, theme);
    for (int i = 0; i < SLOT_COUNT; i++) {
      refreshSlotImagePtr(slots[i]);
      drawSlotTile(tft, tileSprite, i, slots[i], theme);
    }
  } else {
    drawSplashScreen(tft, theme, "Waiting for Zandeck desktop app...");
  }
  tft.endWrite();
}

static void loadPrefsBeforeInit() {
#if defined(ZANDECK_BOARD_RP2040)
  EEPROM.begin(64);
  EEPROM.get(0, savedCfg);
  if (savedCfg.magic != SAVED_MAGIC) {
    memset(&savedCfg, 0, sizeof(savedCfg));
    savedCfg.magic = SAVED_MAGIC;
    savedCfg.rot = 1;
    savedCfg.hasCal = 0;
    savedCfg.driverId = DRV_ILI9488;
    savedCfg.invertColors = 0;
  }
  screenRotation = (savedCfg.rot == 3) ? 3 : 1;
  displayDriver  = (savedCfg.driverId <= DRV_ILI9486) ? savedCfg.driverId : DRV_ILI9488;
  invertColors   = savedCfg.invertColors != 0;
#else
  prefs.begin("zandeck", true);
  uint8_t savedRot = prefs.getUChar("rot", 1);
  screenRotation = (savedRot == 3) ? 3 : 1;
  uint8_t savedDrv = prefs.getUChar("drv", DRV_ILI9488);
  displayDriver  = (savedDrv <= DRV_ILI9486) ? savedDrv : DRV_ILI9488;
  invertColors   = prefs.getUChar("inv", 0) != 0;
  if (prefs.getBytesLength("tcal") == sizeof(savedCalData)) {
    prefs.getBytes("tcal", savedCalData, sizeof(savedCalData));
    savedHasCal = 1;
  }
  prefs.end();
#endif
}

static void applyDisplayInit() {
  tft.selectDriver(displayDriver, invertColors);
  tft.init();
  tft.setColorDepth(16);
  tft.setRotation(screenRotation);
#if defined(ZANDECK_BOARD_RP2040)
  if (savedCfg.hasCal) {
    tft.setTouchCalibrate(savedCfg.calData);
  }
#else
  if (savedHasCal) {
    tft.setTouchCalibrate(savedCalData);
  }
#endif
  applyBrightness(theme.brightness, true);
}

static void saveDisplayDriver(uint8_t drv, bool inv) {
  displayDriver = (drv <= DRV_ILI9486) ? drv : DRV_ILI9488;
  invertColors  = inv;
#if defined(ZANDECK_BOARD_RP2040)
  savedCfg.magic = SAVED_MAGIC;
  savedCfg.driverId = displayDriver;
  savedCfg.invertColors = invertColors ? 1 : 0;
  EEPROM.put(0, savedCfg);
  EEPROM.commit();
#else
  prefs.begin("zandeck", false);
  prefs.putUChar("drv", displayDriver);
  prefs.putUChar("inv", invertColors ? 1 : 0);
  prefs.end();
#endif
  applyDisplayInit();
  redrawFullUI();
  sendReadyPacket();
}

static void drawColorTestScreen() {
  // Top half: 6 vivid color bars (Red, Green, Blue, Yellow, Cyan, Magenta)
  const uint32_t barColors[6] = { 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00, 0x00FFFF, 0xFF00FF };
  const int barW = SCREEN_W / 6;
  for (int i = 0; i < 6; i++) {
    tft.fillRect(i * barW, 0, (i == 5) ? (SCREEN_W - i * barW) : barW, SCREEN_H / 2, barColors[i]);
  }

  // Bottom-left: black/white checkerboard; Bottom-right: smooth greyscale ramp
  const int halfY = SCREEN_H / 2;
  const int halfX = SCREEN_W / 2;
  for (int y = halfY; y < SCREEN_H; y += 20) {
    for (int x = 0; x < halfX; x += 20) {
      bool light = (((x / 20) + ((y - halfY) / 20)) % 2) == 0;
      tft.fillRect(x, y, 20, 20, light ? 0xEAEAEA : 0x1A1A1A);
    }
  }
  for (int i = 0; i < 8; i++) {
    uint8_t g = (uint8_t)(i * 36);
    uint32_t col = ((uint32_t)g << 16) | ((uint32_t)g << 8) | g;
    int gx = halfX + i * (halfX / 8);
    tft.fillRect(gx, halfY, (i == 7) ? (SCREEN_W - gx) : (halfX / 8), SCREEN_H - halfY, col);
  }

  // 4 bright corner crosshairs to verify orientation & bounds
  tft.drawRect(0, 0, SCREEN_W, SCREEN_H, 0xFFFFFF);
  tft.drawRect(1, 1, SCREEN_W - 2, SCREEN_H - 2, 0xFFFFFF);
  tft.fillCircle(14, 14, 7, 0xFFFFFF);
  tft.fillCircle(SCREEN_W - 15, 14, 7, 0xFFFFFF);
  tft.fillCircle(14, SCREEN_H - 15, 7, 0xFFFFFF);
  tft.fillCircle(SCREEN_W - 15, SCREEN_H - 15, 7, 0xFFFFFF);

  // Center diagnostic badge showing active driver & exact GPIO pinout
  tft.fillRoundRect(58, 92, 364, 136, 14, 0x111111);
  tft.drawRoundRect(58, 92, 364, 136, 14, 0xFFFFFF);
  tft.drawRoundRect(59, 93, 362, 134, 13, 0xD92020);
  tft.setTextDatum(middle_center);
  tft.setFont(&fonts::FreeSansBold12pt7b);
  tft.setTextColor(0xFFFFFF, 0x111111);
  tft.drawString("ZANDECK DISPLAY OK", SCREEN_W / 2, 126);

  tft.setFont(&fonts::Font2);
  tft.setTextColor(0xFFD166, 0x111111);
  String drvInfo = String(ZANDECK_BOARD_NAME) + "  |  " + tft.driverName() + (invertColors ? " (INV)" : "");
  tft.drawString(drvInfo, SCREEN_W / 2, 160);

  tft.setFont(&fonts::Font0);
  tft.setTextColor(0xCCCCCC, 0x111111);
  char pinBuf[96];
  snprintf(
    pinBuf, sizeof(pinBuf),
    "CS:%d  RST:%d  DC:%d  MOSI:%d  SCK:%d  BL:%d",
    PIN_TFT_CS, PIN_TFT_RST, PIN_TFT_DC, PIN_TFT_MOSI, PIN_TFT_SCK, PIN_TFT_BL
  );
  tft.drawString(pinBuf, SCREEN_W / 2, 196);
}

// Zero-Library Software Bit-Bang SPI Diagnostic (bypasses LovyanGFX & HW SPI)
// Draws 4 vivid bands (RED / GREEN / BLUE / BLACK) at ~500 kHz to isolate
// wiring vs driver/SPI issues with 100% certainty.
static inline void bbWriteByte(int pinSck, int pinMosi, uint8_t b) {
  for (int i = 7; i >= 0; i--) {
    digitalWrite(pinMosi, (b & (1 << i)) ? HIGH : LOW);
    digitalWrite(pinSck, HIGH);
    digitalWrite(pinSck, LOW);
  }
}

static inline uint8_t bbTransferByteSlow(int pinSck, int pinMosi, int pinMiso, uint8_t outByte) {
  uint8_t inByte = 0;
  for (int i = 7; i >= 0; i--) {
    digitalWrite(pinMosi, (outByte & (1 << i)) ? HIGH : LOW);
    delayMicroseconds(2);
    digitalWrite(pinSck, HIGH);
    delayMicroseconds(2);
    inByte = (uint8_t)((inByte << 1) | (digitalRead(pinMiso) ? 1 : 0));
    digitalWrite(pinSck, LOW);
    delayMicroseconds(2);
  }
  return inByte;
}

static void bbCmd(int cs, int dc, int sck, int mosi, uint8_t cmd) {
  digitalWrite(dc, LOW);
  delayMicroseconds(1);
  digitalWrite(cs, LOW);
  delayMicroseconds(1);
  bbWriteByte(sck, mosi, cmd);
  delayMicroseconds(1);
  digitalWrite(cs, HIGH);
}

static void bbData(int cs, int dc, int sck, int mosi, uint8_t data) {
  digitalWrite(dc, HIGH);
  delayMicroseconds(1);
  digitalWrite(cs, LOW);
  delayMicroseconds(1);
  bbWriteByte(sck, mosi, data);
  delayMicroseconds(1);
  digitalWrite(cs, HIGH);
}

static void runRawBitBangTest(int cs, int rst, int dc, int mosi, int sck, bool mode16 = false, bool quickBand = false) {
  pinMode(cs, OUTPUT);
  pinMode(rst, OUTPUT);
  pinMode(dc, OUTPUT);
  pinMode(mosi, OUTPUT);
  pinMode(sck, OUTPUT);

  digitalWrite(cs, HIGH);
  digitalWrite(dc, HIGH);
  digitalWrite(sck, LOW);
  digitalWrite(mosi, LOW);

  // Hard hardware reset pulse
  digitalWrite(rst, HIGH); delay(15);
  digitalWrite(rst, LOW);  delay(35);
  digitalWrite(rst, HIGH); delay(120);

  bbCmd(cs, dc, sck, mosi, 0x01); // SWRESET
  delay(120);

  // Standard ILI9488 power/VCOM init (safely ignored by ST7796/ILI9486)
  bbCmd(cs, dc, sck, mosi, 0xC0); bbData(cs, dc, sck, mosi, 0x17); bbData(cs, dc, sck, mosi, 0x15);
  bbCmd(cs, dc, sck, mosi, 0xC1); bbData(cs, dc, sck, mosi, 0x41);
  bbCmd(cs, dc, sck, mosi, 0xC5); bbData(cs, dc, sck, mosi, 0x00); bbData(cs, dc, sck, mosi, 0x12); bbData(cs, dc, sck, mosi, 0x80);
  bbCmd(cs, dc, sck, mosi, 0xB6); bbData(cs, dc, sck, mosi, 0x02); bbData(cs, dc, sck, mosi, 0x02); bbData(cs, dc, sck, mosi, 0x3B);

  // 0x66 = 18-bit RGB666 (works on ILI9488, ST7796, ILI9486); 0x55 = 16-bit RGB565
  bbCmd(cs, dc, sck, mosi, 0x3A);
  bbData(cs, dc, sck, mosi, mode16 ? 0x55 : 0x66);

  bbCmd(cs, dc, sck, mosi, 0x36); // MADCTL
  bbData(cs, dc, sck, mosi, 0x48);

  bbCmd(cs, dc, sck, mosi, 0x11); // SLPOUT
  delay(120);
  bbCmd(cs, dc, sck, mosi, 0x20); // INVOFF
  bbCmd(cs, dc, sck, mosi, 0x29); // DISPON
  delay(30);

  const int totalRows = quickBand ? 240 : 480;
  const int bandRows  = totalRows / 4;

  // Column address 0..319
  bbCmd(cs, dc, sck, mosi, 0x2A);
  bbData(cs, dc, sck, mosi, 0x00); bbData(cs, dc, sck, mosi, 0x00);
  bbData(cs, dc, sck, mosi, 0x01); bbData(cs, dc, sck, mosi, 0x3F);

  // Page address 0..(totalRows-1)
  bbCmd(cs, dc, sck, mosi, 0x2B);
  bbData(cs, dc, sck, mosi, 0x00); bbData(cs, dc, sck, mosi, 0x00);
  bbData(cs, dc, sck, mosi, (uint8_t)((totalRows - 1) >> 8));
  bbData(cs, dc, sck, mosi, (uint8_t)((totalRows - 1) & 0xFF));

  // RAMWR: 4 vivid bands (RED, GREEN, BLUE, BLACK)
  bbCmd(cs, dc, sck, mosi, 0x2C);
  digitalWrite(dc, HIGH);
  digitalWrite(cs, LOW);

  const uint8_t bands[4][3] = {
    { 0xFC, 0x00, 0x00 }, // RED
    { 0x00, 0xFC, 0x00 }, // GREEN
    { 0x00, 0x00, 0xFC }, // BLUE
    { 0x00, 0x00, 0x00 }, // BLACK
  };
  for (int b = 0; b < 4; b++) {
    uint8_t r = bands[b][0], g = bands[b][1], bl = bands[b][2];
    uint16_t rgb565 = (uint16_t)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (bl >> 3));
    uint8_t hi = (uint8_t)(rgb565 >> 8), lo = (uint8_t)(rgb565 & 0xFF);
    for (uint32_t px = 0; px < (uint32_t)320 * (uint32_t)bandRows; px++) {
      if (mode16) {
        bbWriteByte(sck, mosi, hi);
        bbWriteByte(sck, mosi, lo);
      } else {
        bbWriteByte(sck, mosi, r);
        bbWriteByte(sck, mosi, g);
        bbWriteByte(sck, mosi, bl);
      }
    }
  }
  digitalWrite(cs, HIGH);
}

static void runResetPinTest() {
  const int pins[5] = { PIN_TFT_DC, PIN_TFT_RST, PIN_TFT_SCK, PIN_TFT_MOSI, PIN_TFT_CS };
  for (int i = 0; i < 5; i++) {
    pinMode(pins[i], OUTPUT);
    digitalWrite(pins[i], HIGH);
  }
  Serial.println("{\"t\":\"rsttest\",\"msg\":\"Pulsing each display pin LOW for 250ms - note which GP makes the screen flash!\"}");
  Serial.flush();
  delay(800);
  for (int i = 0; i < 5; i++) {
    Serial.printf("{\"t\":\"rsttest\",\"pin\":%d,\"msg\":\"Pulsing GP%d LOW...\"}\n", pins[i], pins[i]);
    Serial.flush();
    digitalWrite(pins[i], LOW);
    delay(250);
    digitalWrite(pins[i], HIGH);
    delay(1600);
  }
  Serial.println("{\"t\":\"rsttest_done\",\"msg\":\"Done. Whichever GP made the screen flash is wired to RESET.\"}");
}

static void runFullPinoutScan(int fixedRst) {
  const int allPins[5] = { PIN_TFT_DC, PIN_TFT_RST, PIN_TFT_SCK, PIN_TFT_MOSI, PIN_TFT_CS };
  int rem[4] = {0};
  int rIdx = 0;
  for (int i = 0; i < 5; i++) {
    if (allPins[i] != fixedRst && rIdx < 4) rem[rIdx++] = allPins[i];
  }
  if (rIdx != 4) {
    fixedRst = PIN_TFT_RST;
    rem[0] = PIN_TFT_CS; rem[1] = PIN_TFT_DC; rem[2] = PIN_TFT_MOSI; rem[3] = PIN_TFT_SCK;
  }

  Serial.printf("{\"t\":\"allscan\",\"rst\":%d,\"msg\":\"Testing all 24 permutations with RST=GP%d - watch for RED/GREEN/BLUE/BLACK bands!\"}\n", fixedRst, fixedRst);
  Serial.flush();

  int step = 0;
  for (int a = 0; a < 4; a++) {
    for (int b = 0; b < 4; b++) {
      if (b == a) continue;
      for (int c = 0; c < 4; c++) {
        if (c == a || c == b) continue;
        int d = 6 - a - b - c;
        step++;
        int cs = rem[a], dc = rem[b], mosi = rem[c], sck = rem[d];
        Serial.printf(
          "{\"t\":\"allscan\",\"step\":%d,\"of\":24,\"cs\":%d,\"rst\":%d,\"dc\":%d,\"mosi\":%d,\"sck\":%d}\n",
          step, cs, fixedRst, dc, mosi, sck
        );
        Serial.flush();
        runRawBitBangTest(cs, fixedRst, dc, mosi, sck, false, true);
        delay(900);
      }
    }
  }
  Serial.println("{\"t\":\"allscan_done\",\"msg\":\"All 24 permutations finished. Send REINIT for normal UI.\"}");
}

static void runReadChipId(int pinMiso) {
  pinMode(PIN_TFT_CS, OUTPUT);
  pinMode(PIN_TFT_RST, OUTPUT);
  pinMode(PIN_TFT_DC, OUTPUT);
  pinMode(PIN_TFT_MOSI, OUTPUT);
  pinMode(PIN_TFT_SCK, OUTPUT);
  pinMode(pinMiso, INPUT);

  digitalWrite(PIN_TFT_CS, HIGH);
  digitalWrite(PIN_TFT_DC, HIGH);
  digitalWrite(PIN_TFT_SCK, LOW);
  digitalWrite(PIN_TFT_MOSI, LOW);

  digitalWrite(PIN_TFT_RST, HIGH); delay(15);
  digitalWrite(PIN_TFT_RST, LOW);  delay(35);
  digitalWrite(PIN_TFT_RST, HIGH); delay(120);

  auto readReg = [&](uint8_t reg, uint8_t* buf, int n) {
    digitalWrite(PIN_TFT_DC, LOW);
    delayMicroseconds(2);
    digitalWrite(PIN_TFT_CS, LOW);
    delayMicroseconds(2);
    bbTransferByteSlow(PIN_TFT_SCK, PIN_TFT_MOSI, pinMiso, reg);
    digitalWrite(PIN_TFT_DC, HIGH);
    delayMicroseconds(2);
    for (int i = 0; i < n; i++) {
      buf[i] = bbTransferByteSlow(PIN_TFT_SCK, PIN_TFT_MOSI, pinMiso, 0x00);
    }
    digitalWrite(PIN_TFT_CS, HIGH);
    delay(5);
  };

  uint8_t r04[4] = {0}, rD3[4] = {0}, r09[5] = {0};
  readReg(0x04, r04, 4);
  readReg(0xD3, rD3, 4);
  readReg(0x09, r09, 5);
  Serial.printf(
    "{\"t\":\"readid\",\"miso\":%d,\"reg04\":\"%02X %02X %02X %02X\",\"regD3\":\"%02X %02X %02X %02X\",\"reg09\":\"%02X %02X %02X %02X %02X\"}\n",
    pinMiso,
    r04[0], r04[1], r04[2], r04[3],
    rD3[0], rD3[1], rD3[2], rD3[3],
    r09[0], r09[1], r09[2], r09[3], r09[4]
  );
}

static void runPinoutScan() {
  struct PinCandidate {
    const char* label;
    int cs, rst, dc, mosi, sck;
  };
  const PinCandidate candidates[] = {
    { "#1 Default",           PIN_TFT_CS,   PIN_TFT_RST,  PIN_TFT_DC,   PIN_TFT_MOSI, PIN_TFT_SCK  },
    { "#2 MOSI/SCK swapped",  PIN_TFT_CS,   PIN_TFT_RST,  PIN_TFT_DC,   PIN_TFT_SCK,  PIN_TFT_MOSI },
    { "#3 DC/RST swapped",    PIN_TFT_CS,   PIN_TFT_DC,   PIN_TFT_RST,  PIN_TFT_MOSI, PIN_TFT_SCK  },
    { "#4 Both pairs swapped",PIN_TFT_CS,   PIN_TFT_DC,   PIN_TFT_RST,  PIN_TFT_SCK,  PIN_TFT_MOSI },
    { "#5 CS/DC swapped",     PIN_TFT_DC,   PIN_TFT_RST,  PIN_TFT_CS,   PIN_TFT_MOSI, PIN_TFT_SCK  },
#if defined(ZANDECK_BOARD_RP2040)
    { "#6 Straight GP0-3,5",  0,            1,            2,            3,            5            },
#endif
  };
  const int count = (int)(sizeof(candidates) / sizeof(candidates[0]));
  Serial.println("{\"t\":\"scan\",\"msg\":\"Starting pinout scan - watch screen for RED/GREEN/BLUE/BLACK bands!\"}");
  for (int i = 0; i < count; i++) {
    const auto& c = candidates[i];
    Serial.printf(
      "{\"t\":\"scan\",\"step\":%d,\"of\":%d,\"label\":\"%s\",\"cs\":%d,\"rst\":%d,\"dc\":%d,\"mosi\":%d,\"sck\":%d}\n",
      i + 1, count, c.label, c.cs, c.rst, c.dc, c.mosi, c.sck
    );
    Serial.flush();
    runRawBitBangTest(c.cs, c.rst, c.dc, c.mosi, c.sck, false, false);
    delay(2200);
  }
  Serial.println("{\"t\":\"scan_done\",\"msg\":\"Scan finished. Send REINIT to return to Zandeck UI.\"}");
}

static void saveRotation(uint8_t rot) {
  screenRotation = (rot == 3) ? 3 : 1;
#if defined(ZANDECK_BOARD_RP2040)
  savedCfg.magic = SAVED_MAGIC;
  savedCfg.rot = screenRotation;
  EEPROM.put(0, savedCfg);
  EEPROM.commit();
#else
  prefs.begin("zandeck", false);
  prefs.putUChar("rot", screenRotation);
  prefs.end();
#endif
  tft.setRotation(screenRotation);
  redrawFullUI();
}

static void runTouchCalibration() {
  tft.fillScreen(theme.bg);
  tft.setTextDatum(middle_center);
  tft.setFont(&fonts::FreeSansBold9pt7b);
  tft.setTextColor(theme.text, theme.bg);
  tft.drawString("Touch Calibration", SCREEN_W / 2, SCREEN_H / 2 - 14);
  tft.setFont(&fonts::Font2);
  tft.setTextColor(theme.muted, theme.bg);
  tft.drawString("Tap each corner crosshair accurately", SCREEN_W / 2, SCREEN_H / 2 + 12);

  uint16_t calData[8] = {0};
  tft.calibrateTouch(calData, theme.accent, theme.bg, 18);

#if defined(ZANDECK_BOARD_RP2040)
  savedCfg.magic = SAVED_MAGIC;
  savedCfg.rot = screenRotation;
  savedCfg.hasCal = 1;
  memcpy(savedCfg.calData, calData, sizeof(calData));
  EEPROM.put(0, savedCfg);
  EEPROM.commit();
#else
  savedHasCal = 1;
  memcpy(savedCalData, calData, sizeof(calData));
  prefs.begin("zandeck", false);
  prefs.putBytes("tcal", calData, sizeof(calData));
  prefs.end();
#endif

  if (hasSyncedOnce) {
    drawFrameBackground(tft, theme);
    for (int i = 0; i < SLOT_COUNT; i++) {
      drawSlotTile(tft, tileSprite, i, slots[i], theme);
    }
  } else {
    drawSplashScreen(tft, theme, "Touch calibrated! Connect USB in Zandeck.");
  }
  Serial.println("{\"t\":\"cal_done\"}");
}

static bool decodeBase64(const char* src, size_t srcLen, uint8_t* dst, size_t dstCap, size_t* outLen) {
  auto b64Val = [](unsigned char c) -> int8_t {
    if (c >= 'A' && c <= 'Z') return (int8_t)(c - 'A');
    if (c >= 'a' && c <= 'z') return (int8_t)(c - 'a' + 26);
    if (c >= '0' && c <= '9') return (int8_t)(c - '0' + 52);
    if (c == '+') return 62;
    if (c == '/') return 63;
    return -1;
  };
  size_t olen = 0;
  uint32_t accum = 0;
  int bits = 0;
  for (size_t i = 0; i < srcLen; i++) {
    unsigned char c = (unsigned char)src[i];
    if (c == '=' || c == '\r' || c == '\n' || c == ' ') continue;
    int8_t v = b64Val(c);
    if (v < 0) return false;
    accum = (accum << 6) | (uint32_t)v;
    bits += 6;
    if (bits >= 8) {
      bits -= 8;
      if (olen >= dstCap) return false;
      dst[olen++] = (uint8_t)((accum >> bits) & 0xFF);
    }
  }
  *outLen = olen;
  return true;
}

static void sendStatusPacket() {
  int activeCount = 0;
  for (int i = 0; i < SLOT_COUNT; i++) {
    if (slots[i].active) activeCount++;
  }
  uint32_t uptimeSec = millis() / 1000UL;
#if defined(ZANDECK_BOARD_RP2040)
  uint32_t freeHeap = (uint32_t)rp2040.getFreeHeap();
#else
  uint32_t freeHeap = (uint32_t)ESP.getFreeHeap();
#endif
  Serial.printf(
    "{\"t\":\"status\",\"board\":\"%s\",\"ver\":\"%s\",\"drv\":\"%s\",\"inv\":%d,\"rot\":%d,\"br\":%d,\"synced\":%d,\"active_slots\":%d,\"uptime_s\":%lu,\"free_heap\":%lu}\n",
    ZANDECK_BOARD_NAME,
    ZANDECK_FW_VERSION,
    tft.driverName(),
    invertColors ? 1 : 0,
    (int)screenRotation,
    (int)theme.brightness,
    hasSyncedOnce ? 1 : 0,
    activeCount,
    (unsigned long)uptimeSec,
    (unsigned long)freeHeap
  );
}

static void handleJsonCommand(const char* rawLine) {
  if (!rawLine) return;
  while (*rawLine == ' ' || *rawLine == '\t') rawLine++;
  if (!rawLine[0]) return;

  // Make a trimmed local copy for plain-text commands (JSON lines handled directly via rawLine)
  if (rawLine[0] != '{') {
    char cmd[96];
    strncpy(cmd, rawLine, sizeof(cmd) - 1);
    cmd[sizeof(cmd) - 1] = '\0';
    size_t clen = strlen(cmd);
    while (clen > 0 && (cmd[clen - 1] == ' ' || cmd[clen - 1] == '\t')) {
      cmd[--clen] = '\0';
    }
    if (!cmd[0]) return;

    // Plain-text diagnostic & control commands from Serial Console
    if (strcasecmp(cmd, "PING") == 0) {
      Serial.println("{\"t\":\"pong\"}");
      return;
    }
    if (strcasecmp(cmd, "CAL") == 0 || strcasecmp(cmd, "CALIBRATE") == 0) {
      runTouchCalibration();
      return;
    }
    if (strcasecmp(cmd, "STATUS") == 0 || strcasecmp(cmd, "INFO") == 0) {
      sendStatusPacket();
      return;
    }
    if (strcasecmp(cmd, "RESTART") == 0 || strcasecmp(cmd, "REBOOT") == 0) {
      Serial.println("{\"t\":\"restart\",\"msg\":\"Rebooting macro pad...\"}");
      Serial.flush();
      delay(80);
#if defined(ZANDECK_BOARD_RP2040)
      rp2040.reboot();
#else
      ESP.restart();
#endif
      return;
    }
    if (strcasecmp(cmd, "ROTATE") == 0 || strcasecmp(cmd, "FLIP") == 0) {
      saveRotation(screenRotation == 1 ? 3 : 1);
      sendReadyPacket();
      return;
    }
    if (strncasecmp(cmd, "BRIGHTNESS ", 11) == 0) {
      int pct = atoi(cmd + 11);
      applyBrightness((uint8_t)constrain(pct, 15, 100), true);
      Serial.printf("{\"t\":\"bl\",\"pct\":%d}\n", (int)theme.brightness);
      return;
    }
    if (strcasecmp(cmd, "BL ON") == 0) {
      applyBrightness(100, true);
      tft.setBrightness(255);
      Serial.println("{\"t\":\"bl\",\"pct\":100,\"pwm\":255}");
      return;
    }
    if (strcasecmp(cmd, "BL OFF") == 0) {
      tft.setBrightness(0);
      Serial.println("{\"t\":\"bl\",\"pct\":0,\"pwm\":0}");
      return;
    }
    if (strncasecmp(cmd, "BL ", 3) == 0 && cmd[3] >= '0' && cmd[3] <= '9') {
      int pct = atoi(cmd + 3);
      if (pct <= 0) {
        tft.setBrightness(0);
        Serial.println("{\"t\":\"bl\",\"pct\":0,\"pwm\":0}");
      } else {
        applyBrightness((uint8_t)constrain(pct, 15, 100), true);
        Serial.printf("{\"t\":\"bl\",\"pct\":%d}\n", (int)theme.brightness);
      }
      return;
    }
    if (strcasecmp(cmd, "HELP") == 0 || strcmp(cmd, "?") == 0) {
      Serial.println("{\"t\":\"help\",\"cmds\":[\"PING\",\"STATUS\",\"CALIBRATE\",\"ROTATE\",\"RESTART\",\"TEST\",\"REINIT\",\"PINS\",\"BL ON\",\"BL 50\",\"BL OFF\",\"BRIGHTNESS <15-100>\",\"INV\",\"DRV ILI9488\",\"DRV ST7796\",\"DRV ILI9486\",\"RAW\",\"RAW16\",\"SCAN\",\"RSTTEST\",\"ALLSCAN\",\"READID\"]}");
      return;
    }
    if (strcasecmp(cmd, "TEST") == 0) {
      tft.startWrite();
      drawColorTestScreen();
      tft.endWrite();
      Serial.printf("{\"t\":\"test\",\"drv\":\"%s\"}\n", tft.driverName());
      return;
    }
    if (strcasecmp(cmd, "RAW") == 0) {
      Serial.printf(
        "{\"t\":\"raw\",\"mode\":\"18bit\",\"cs\":%d,\"rst\":%d,\"dc\":%d,\"mosi\":%d,\"sck\":%d}\n",
        PIN_TFT_CS, PIN_TFT_RST, PIN_TFT_DC, PIN_TFT_MOSI, PIN_TFT_SCK
      );
      Serial.flush();
      runRawBitBangTest(PIN_TFT_CS, PIN_TFT_RST, PIN_TFT_DC, PIN_TFT_MOSI, PIN_TFT_SCK, false);
      Serial.println("{\"t\":\"raw_done\",\"msg\":\"Should show RED/GREEN/BLUE/BLACK bands. Send REINIT for UI.\"}");
      return;
    }
    if (strcasecmp(cmd, "RAW16") == 0) {
      Serial.printf(
        "{\"t\":\"raw\",\"mode\":\"16bit\",\"cs\":%d,\"rst\":%d,\"dc\":%d,\"mosi\":%d,\"sck\":%d}\n",
        PIN_TFT_CS, PIN_TFT_RST, PIN_TFT_DC, PIN_TFT_MOSI, PIN_TFT_SCK
      );
      Serial.flush();
      runRawBitBangTest(PIN_TFT_CS, PIN_TFT_RST, PIN_TFT_DC, PIN_TFT_MOSI, PIN_TFT_SCK, true);
      Serial.println("{\"t\":\"raw_done\",\"msg\":\"16-bit bands sent. Send REINIT for UI.\"}");
      return;
    }
    if (strcasecmp(cmd, "SCAN") == 0) {
      runPinoutScan();
      return;
    }
    if (strcasecmp(cmd, "RSTTEST") == 0) {
      runResetPinTest();
      return;
    }
    if (strncasecmp(cmd, "ALLSCAN", 7) == 0) {
      int rstPin = PIN_TFT_RST;
      if (cmd[7] == ' ' && cmd[8] >= '0' && cmd[8] <= '9') {
        rstPin = atoi(cmd + 8);
      }
      runFullPinoutScan(rstPin);
      return;
    }
    if (strcasecmp(cmd, "READID") == 0) {
#if defined(ZANDECK_BOARD_RP2040)
      runReadChipId(7); // Wire Row 24 SDO(MISO) temporarily to GP7 (RP2040 Right Row 8)
#else
      runReadChipId(PIN_TFT_MISO >= 0 ? PIN_TFT_MISO : 19);
#endif
      return;
    }
    if (strcasecmp(cmd, "REINIT") == 0) {
      applyDisplayInit();
      redrawFullUI();
      sendReadyPacket();
      return;
    }
    if (strcasecmp(cmd, "DRV ST7796") == 0 || strcasecmp(cmd, "DRV 1") == 0) {
      saveDisplayDriver(DRV_ST7796, invertColors);
      return;
    }
    if (strcasecmp(cmd, "DRV ILI9488") == 0 || strcasecmp(cmd, "DRV 0") == 0) {
      saveDisplayDriver(DRV_ILI9488, invertColors);
      return;
    }
    if (strcasecmp(cmd, "DRV ILI9486") == 0 || strcasecmp(cmd, "DRV 2") == 0) {
      saveDisplayDriver(DRV_ILI9486, invertColors);
      return;
    }
    if (strcasecmp(cmd, "INV") == 0) {
      saveDisplayDriver(displayDriver, !invertColors);
      return;
    }
    if (strcasecmp(cmd, "PINS") == 0) {
      Serial.printf(
        "{\"t\":\"pins\",\"drv\":\"%s\",\"cs\":%d,\"rst\":%d,\"dc\":%d,\"mosi\":%d,\"sck\":%d,\"bl\":%d,\"t_clk\":%d,\"t_cs\":%d,\"t_din\":%d,\"t_do\":%d}\n",
        tft.driverName(), PIN_TFT_CS, PIN_TFT_RST, PIN_TFT_DC, PIN_TFT_MOSI, PIN_TFT_SCK, PIN_TFT_BL,
        PIN_TOUCH_SCK, PIN_TOUCH_CS, PIN_TOUCH_MOSI, PIN_TOUCH_MISO
      );
      return;
    }
    Serial.printf("{\"t\":\"err\",\"msg\":\"Unknown command: %s (type HELP for list)\"}\n", cmd);
    return;
  }

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, rawLine);
  if (err) return;

  const char* t = doc["t"] | "";
  lastHostRxMs = millis();

  if (strcmp(t, "hb") == 0) {
    return;
  }

  if (strcmp(t, "bye") == 0) {
    showWaitingForApp();
    return;
  }

  if (strcmp(t, "hello") == 0) {
    sendReadyPacket();
    return;
  }

  if (strcmp(t, "ping") == 0) {
    Serial.println("{\"t\":\"pong\"}");
    return;
  }

  if (strcmp(t, "cal") == 0) {
    runTouchCalibration();
    return;
  }

  if (strcmp(t, "rot") == 0) {
    int v = doc["v"] | 1;
    saveRotation((uint8_t)v);
    sendReadyPacket();
    return;
  }

  if (strcmp(t, "drv") == 0) {
    const char* name = doc["v"] | "";
    uint8_t nextDrv = displayDriver;
    if (strcasecmp(name, "st7796") == 0) nextDrv = DRV_ST7796;
    else if (strcasecmp(name, "ili9486") == 0) nextDrv = DRV_ILI9486;
    else if (strcasecmp(name, "ili9488") == 0) nextDrv = DRV_ILI9488;
    bool nextInv = doc["inv"].is<int>() ? (doc["inv"].as<int>() != 0) : invertColors;
    saveDisplayDriver(nextDrv, nextInv);
    return;
  }

  if (strcmp(t, "theme") == 0) {
    uint32_t nextBg      = parseHexColor(doc["bg"]      | "", theme.bg);
    uint32_t nextPanel   = parseHexColor(doc["panel"]   | "", theme.panel);
    uint32_t nextSurface = parseHexColor(doc["surface"] | "", theme.surface);
    uint32_t nextAccent  = parseHexColor(doc["accent"]  | "", theme.accent);
    uint32_t nextText    = parseHexColor(doc["text"]    | "", theme.text);
    uint32_t nextMuted   = parseHexColor(doc["muted"]   | "", theme.muted);
    uint32_t nextBorder  = parseHexColor(doc["border"]  | "", theme.border);
    bool colorsChanged = (
      nextBg != theme.bg || nextPanel != theme.panel || nextSurface != theme.surface ||
      nextAccent != theme.accent || nextText != theme.text || nextMuted != theme.muted ||
      nextBorder != theme.border
    );
    theme.bg      = nextBg;
    theme.panel   = nextPanel;
    theme.surface = nextSurface;
    theme.accent  = nextAccent;
    theme.text    = nextText;
    theme.muted   = nextMuted;
    theme.border  = nextBorder;

    if (doc["br"].is<int>()) {
      applyBrightness((uint8_t)doc["br"].as<int>());
    }
    if (doc["rot"].is<int>()) {
      uint8_t r = (doc["rot"].as<int>() == 3) ? 3 : 1;
      if (r != screenRotation) {
        saveRotation(r);
        return;
      }
    }
    if (colorsChanged && hasSyncedOnce) {
      tft.startWrite();
      drawFrameBackground(tft, theme);
      for (int i = 0; i < SLOT_COUNT; i++) {
        slotPendingDraw[i] = false;
        refreshSlotImagePtr(slots[i]);
        drawSlotTile(tft, tileSprite, i, slots[i], theme);
      }
      tft.endWrite();
    }
    return;
  }

  if (strcmp(t, "sync_start") == 0) {
    inSyncBatch = true;
    return;
  }

  if (strcmp(t, "sync_end") == 0) {
    inSyncBatch = false;
    if (!hasSyncedOnce) {
      hasSyncedOnce = true;
      redrawFullUI();
      for (int i = 0; i < SLOT_COUNT; i++) slotPendingDraw[i] = false;
    } else {
      bool anyPending = false;
      for (int i = 0; i < SLOT_COUNT; i++) {
        if (slotPendingDraw[i]) { anyPending = true; break; }
      }
      if (anyPending) {
        tft.startWrite();
        for (int i = 0; i < SLOT_COUNT; i++) {
          if (slotPendingDraw[i]) {
            slotPendingDraw[i] = false;
            refreshSlotImagePtr(slots[i]);
            drawSlotTile(tft, tileSprite, i, slots[i], theme);
          }
        }
        tft.endWrite();
      }
    }
    return;
  }

  if (strcmp(t, "bg") == 0) {
    if ((doc["clear"] | 0) != 0) {
      theme.hasWallpaper = false;
      tft.startWrite();
      drawFrameBackground(tft, theme);
      tft.endWrite();
      return;
    }
    const char* b64 = doc["d"] | "";
    int yPos = doc["y"] | 0;
    size_t b64Len = strlen(b64);
    if (b64Len == 0) return;
    size_t maxOut = (b64Len * 3) / 4 + 4;
    if (maxOut > MAX_SLOT_JPG) return;
    size_t decodedLen = 0;
    if (!decodeBase64(b64, b64Len, decodeScratch, MAX_SLOT_JPG, &decodedLen) || decodedLen == 0) return;
    theme.hasWallpaper = true;
    theme.btnOpacity = (uint8_t)constrain((int)(doc["op"] | (int)theme.btnOpacity), 0, 100);
    hasSyncedOnce = true;
    tft.startWrite();
    tft.drawJpg(decodeScratch, decodedLen, 0, yPos);
    tft.endWrite();
    return;
  }

  if (strcmp(t, "grid") == 0) {
    int cols = doc["c"] | 5;
    int rows = doc["r"] | 3;
    applyGridLayout(cols, rows);
    for (int i = 0; i < MAX_SLOT_COUNT; i++) {
      slots[i].active = false;
      slots[i].jpgData = nullptr;
      slots[i].jpgLen = 0;
      slotPendingDraw[i] = false;
    }
    tileSprite.deleteSprite();
    tileSprite.createSprite(TILE_W + GAP_X, TILE_H);
    theme.hasWallpaper = false;
    if (hasSyncedOnce) {
      tft.startWrite();
      drawFrameBackground(tft, theme);
      tft.endWrite();
    }
    return;
  }

  if (strcmp(t, "slot") == 0) {
    int slotNum = doc["i"] | 0; // 1..15
    if (slotNum < 1 || slotNum > SLOT_COUNT) return;
    int idx = slotNum - 1;

    if (!hasSyncedOnce && !inSyncBatch) {
      hasSyncedOnce = true;
      tft.startWrite();
      drawFrameBackground(tft, theme);
      tft.endWrite();
    }

    SlotState& s = slots[idx];
    s.active   = (doc["a"] | 0) != 0;
    s.isWidget = (doc["w"] | 0) != 0;
    s.isCover  = (doc["cov"] | 0) != 0;
    s.spanRole = (uint8_t)constrain((int)(doc["sr"] | 0), 0, 3);

    const char* cStr = doc["c"] | "";
    if (cStr && cStr[0] == '#' && strlen(cStr) >= 7) {
      s.hasCustomColor = true;
      s.color = parseHexColor(cStr, theme.surface);
    } else {
      s.hasCustomColor = false;
      s.color = theme.surface;
    }

    const char* lStr = doc["l"] | "";
    strncpy(s.label, lStr, sizeof(s.label) - 1);
    s.label[sizeof(s.label) - 1] = '\0';

    const char* hStr = doc["h"] | "";
    bool expectingNewImg = false;
    if (!hStr || !hStr[0]) {
      s.imgHash[0] = '\0';
      s.jpgData = nullptr;
      s.jpgLen = 0;
    } else {
      IconCacheEntry* cached = iconCache.find(hStr);
      if (cached) {
        strncpy(s.imgHash, hStr, sizeof(s.imgHash) - 1);
        s.imgHash[sizeof(s.imgHash) - 1] = '\0';
        s.jpgData = cached->data;
        s.jpgLen  = cached->len;
        s.imgSize = cached->imgSize;
        s.isCover = cached->isCover;
      } else {
        // New image arriving right after this packet via {"t":"img",...}
        strncpy(s.imgHash, hStr, sizeof(s.imgHash) - 1);
        s.imgHash[sizeof(s.imgHash) - 1] = '\0';
        s.jpgData = nullptr;
        s.jpgLen  = 0;
        expectingNewImg = true;
      }
    }

    if (inSyncBatch || expectingNewImg) {
      slotPendingDraw[idx] = true;
    } else {
      slotPendingDraw[idx] = false;
      refreshSlotImagePtr(s);
      tft.startWrite();
      drawSlotTile(tft, tileSprite, idx, s, theme);
      tft.endWrite();
    }
    return;
  }

  if (strcmp(t, "img") == 0) {
    int slotNum = doc["i"] | 0;
    if (slotNum < 1 || slotNum > SLOT_COUNT) return;
    int idx = slotNum - 1;

    const char* b64  = doc["d"] | "";
    const char* hStr = doc["h"] | "";
    size_t b64Len = strlen(b64);
    if (b64Len == 0) return;

    size_t maxOut = (b64Len * 3) / 4 + 4;
    if (maxOut > MAX_SLOT_JPG) return;

    size_t decodedLen = 0;
    if (!decodeBase64(b64, b64Len, decodeScratch, sizeof(decodeScratch), &decodedLen) || decodedLen == 0) return;

    bool    isCov = (doc["cov"] | 0) != 0;
    uint8_t imgSz = (uint8_t)constrain((int)(doc["sz"] | 46), 24, 82);
    IconCacheEntry* entry = iconCache.put(hStr, decodeScratch, (uint16_t)decodedLen, imgSz, isCov, isSlotHashActive);

    SlotState& s = slots[idx];
    s.isCover = isCov;
    s.imgSize = imgSz;
    strncpy(s.imgHash, hStr, sizeof(s.imgHash) - 1);
    s.imgHash[sizeof(s.imgHash) - 1] = '\0';
    if (entry) {
      s.jpgData = entry->data;
      s.jpgLen  = entry->len;
    } else {
      s.jpgData = nullptr;
      s.jpgLen  = 0;
    }

    if (inSyncBatch) {
      slotPendingDraw[idx] = true;
    } else {
      if (!hasSyncedOnce) {
        hasSyncedOnce = true;
        tft.startWrite();
        drawFrameBackground(tft, theme);
        tft.endWrite();
      }
      slotPendingDraw[idx] = false;
      refreshSlotImagePtr(s);
      tft.startWrite();
      drawSlotTile(tft, tileSprite, idx, s, theme);
      tft.endWrite();
    }
    return;
  }
}

static bool rxOverflow = false;

static void pollSerial() {
  while (Serial.available() > 0) {
    int ch = Serial.read();
    if (ch < 0) break;
    if (ch == '\r') continue;
    if (ch == '\n') {
      if (!rxOverflow && rxLen > 0) {
        rxBuf[rxLen] = '\0';
        handleJsonCommand(rxBuf);
      }
      rxLen = 0;
      rxOverflow = false;
    } else if (!rxOverflow && rxLen < RX_BUF_SIZE - 1) {
      rxBuf[rxLen++] = (char)ch;
    } else {
      // Overflow guard: discard remainder of oversized line until next newline
      rxOverflow = true;
      rxLen = 0;
    }
  }
}

static void pollTouch() {
  uint32_t now = millis();
  if (now - lastTouchPollMs < 16) return; // ~60 Hz touch poll
  lastTouchPollMs = now;

  int32_t tx = 0, ty = 0;
  bool touched = tft.getTouch(&tx, &ty);

  if (touched) {
    if (!hasSyncedOnce) return;
    int hit = hitTestSlot(tx, ty);
    if (activeTouchSlot == -1) {
      // Fresh press (debounce 40ms after last release)
      if (hit >= 0 && slots[hit].active && (now - lastReleaseMs) > 40) {
        activeTouchSlot = hit;
        slots[hit].pressed = true;
        refreshSlotImagePtr(slots[hit]);
        tft.startWrite();
        drawSlotTile(tft, tileSprite, hit, slots[hit], theme);
        tft.endWrite();
        Serial.printf("{\"t\":\"down\",\"s\":%d}\n", hit + 1);
      }
    } else if (hit != activeTouchSlot) {
      // Finger slid off the active key -> release cleanly
      int prev = activeTouchSlot;
      activeTouchSlot = -1;
      lastReleaseMs = now;
      slots[prev].pressed = false;
      refreshSlotImagePtr(slots[prev]);
      tft.startWrite();
      drawSlotTile(tft, tileSprite, prev, slots[prev], theme);
      tft.endWrite();
      Serial.printf("{\"t\":\"up\",\"s\":%d}\n", prev + 1);
    }
  } else if (activeTouchSlot != -1) {
    int prev = activeTouchSlot;
    activeTouchSlot = -1;
    lastReleaseMs = now;
    slots[prev].pressed = false;
    refreshSlotImagePtr(slots[prev]);
    tft.startWrite();
    drawSlotTile(tft, tileSprite, prev, slots[prev], theme);
    tft.endWrite();
    Serial.printf("{\"t\":\"up\",\"s\":%d}\n", prev + 1);
  }
}

void setup() {
#if !defined(ZANDECK_BOARD_RP2040)
  Serial.setRxBufferSize(32768);
#endif
  Serial.begin(460800);

  // Brief wait for native USB-CDC enumeration (RP2040 / S2 / S3) without blocking standalone boot
  uint32_t t0 = millis();
  while (!Serial && (millis() - t0) < 1200) {
    delay(10);
  }

  loadPrefsBeforeInit();
  applyDisplayInit();

  tileSprite.setColorDepth(16);
  tileSprite.createSprite(TILE_W + GAP_X, TILE_H);

  drawSplashScreen(tft, theme, "Waiting for Zandeck desktop app...");
  sendReadyPacket();
}

void loop() {
  pollSerial();
  pollTouch();
  if (hasSyncedOnce && lastHostRxMs > 0 && (millis() - lastHostRxMs) > HOST_TIMEOUT_MS) {
    showWaitingForApp();
  }
}
