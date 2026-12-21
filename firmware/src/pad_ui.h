#pragma once
#include <Arduino.h>
#include "board_pins.h"

#if defined(ZANDECK_BOARD_GUITION43)
static constexpr int SCREEN_W = 480;
static constexpr int SCREEN_H = 272;
static constexpr int DEF_PAD_X = 9;
static constexpr int DEF_PAD_Y = 10;
static constexpr int DEF_GAP_X = 8;
static constexpr int DEF_GAP_Y = 6;
static constexpr int DEF_TILE_W = 86;
static constexpr int DEF_TILE_H = 80;
static constexpr int TILE_R    = 11;
#elif defined(ZANDECK_BOARD_CYD28)
static constexpr int SCREEN_W = 320;
static constexpr int SCREEN_H = 240;
static constexpr int DEF_PAD_X = 5;
static constexpr int DEF_PAD_Y = 7;
static constexpr int DEF_GAP_X = 5;
static constexpr int DEF_GAP_Y = 5;
static constexpr int DEF_TILE_W = 58;
static constexpr int DEF_TILE_H = 72;
static constexpr int TILE_R    = 9;
#else
static constexpr int SCREEN_W = 480;
static constexpr int SCREEN_H = 320;
static constexpr int DEF_PAD_X = 9;
static constexpr int DEF_PAD_Y = 11;
static constexpr int DEF_GAP_X = 8;
static constexpr int DEF_GAP_Y = 8;
static constexpr int DEF_TILE_W = 86;
static constexpr int DEF_TILE_H = 94;
static constexpr int TILE_R    = 12;
#endif
static constexpr int MAX_SLOT_COUNT = 24;
static int PAD_X      = DEF_PAD_X;
static int PAD_Y      = DEF_PAD_Y;
static int GAP_X      = DEF_GAP_X;
static int GAP_Y      = DEF_GAP_Y;
static int TILE_W     = DEF_TILE_W;
static int TILE_H     = DEF_TILE_H;
static int GRID_COLS  = 5;
static int GRID_ROWS  = 3;
static int SLOT_COUNT = 15;

static inline void applyGridLayout(int cols, int rows) {
  if (cols < 2) cols = 2;
  if (cols > 6) cols = 6;
  if (rows < 2) rows = 2;
  if (rows > 4) rows = 4;
  GRID_COLS = cols;
  GRID_ROWS = rows;
  SLOT_COUNT = cols * rows;
  if (cols == 5 && rows == 3) {
    PAD_X = DEF_PAD_X;
    PAD_Y = DEF_PAD_Y;
    GAP_X = DEF_GAP_X;
    GAP_Y = DEF_GAP_Y;
    TILE_W = DEF_TILE_W;
    TILE_H = DEF_TILE_H;
    return;
  }
  int gx = max(4, (int)lroundf(SCREEN_W * 0.016f));
  int gy = max(4, (int)lroundf(SCREEN_H * 0.024f));
  int px = max(4, (int)lroundf(SCREEN_W * 0.018f));
  int py = max(4, (int)lroundf(SCREEN_H * 0.032f));
  int tw = max(24, (SCREEN_W - 2 * px - (cols - 1) * gx) / cols);
  int th = max(24, (SCREEN_H - 2 * py - (rows - 1) * gy) / rows);
  px = max(2, (SCREEN_W - (cols * tw + (cols - 1) * gx)) / 2);
  py = max(2, (SCREEN_H - (rows * th + (rows - 1) * gy)) / 2);
  GAP_X = gx;
  GAP_Y = gy;
  PAD_X = px;
  PAD_Y = py;
  TILE_W = tw;
  TILE_H = th;
}

static constexpr size_t MAX_SLOT_JPG = 6144;
static constexpr int    ICON_CACHE_CAP = 48;
static constexpr size_t ICON_CACHE_MAX_BYTES = 73728; // 72 KB cap (fits comfortably in RP2040 264KB & ESP32 SRAM)

struct ThemeColors {
  uint32_t bg      = 0x120c09;
  uint32_t panel   = 0x1b120d;
  uint32_t surface = 0x251a13;
  uint32_t accent  = 0xd92020;
  uint32_t text    = 0xf3e5d8;
  uint32_t muted   = 0x8c7362;
  uint32_t border  = 0x36251b;
  uint8_t  brightness = 100;
  uint8_t  btnOpacity = 100;
  bool     hasWallpaper = false;
};

struct IconCacheEntry {
  char     hash[16] = {0};
  uint8_t* data     = nullptr;
  uint16_t len      = 0;
  uint8_t  imgSize  = 46;
  bool     isCover  = false;
  uint32_t lastUsed = 0;
};

struct IconCache {
  IconCacheEntry entries[ICON_CACHE_CAP];
  size_t         totalBytes = 0;
  uint32_t       tick       = 1;

  IconCacheEntry* find(const char* h) {
    if (!h || !h[0]) return nullptr;
    for (int i = 0; i < ICON_CACHE_CAP; i++) {
      if (entries[i].data && entries[i].hash[0] && strcmp(entries[i].hash, h) == 0) {
        entries[i].lastUsed = ++tick;
        return &entries[i];
      }
    }
    return nullptr;
  }

  void evictOne(const char* keepHash = nullptr, bool (*isPinned)(const char*) = nullptr) {
    int victim = -1;
    uint32_t oldest = 0xFFFFFFFFUL;
    for (int pass = 0; pass < 2 && victim < 0; pass++) {
      for (int i = 0; i < ICON_CACHE_CAP; i++) {
        if (!entries[i].data) continue;
        if (keepHash && keepHash[0] && strcmp(entries[i].hash, keepHash) == 0) continue;
        if (pass == 0 && isPinned && isPinned(entries[i].hash)) continue;
        if (entries[i].lastUsed < oldest) {
          oldest = entries[i].lastUsed;
          victim = i;
        }
      }
    }
    if (victim >= 0) {
      free(entries[victim].data);
      if (totalBytes >= entries[victim].len) totalBytes -= entries[victim].len;
      else totalBytes = 0;
      entries[victim].data = nullptr;
      entries[victim].len = 0;
      entries[victim].hash[0] = '\0';
      entries[victim].lastUsed = 0;
    }
  }

  IconCacheEntry* put(
      const char* h,
      const uint8_t* src,
      uint16_t len,
      uint8_t imgSize,
      bool isCover,
      bool (*isPinned)(const char*) = nullptr
  ) {
    if (!h || !h[0] || !src || len == 0 || len > MAX_SLOT_JPG) return nullptr;
    IconCacheEntry* existing = find(h);
    if (existing) {
      if (existing->len == len && memcmp(existing->data, src, len) == 0) {
        existing->imgSize = imgSize;
        existing->isCover = isCover;
        return existing;
      }
      if (totalBytes >= existing->len) totalBytes -= existing->len;
      else totalBytes = 0;
      free(existing->data);
      existing->data = nullptr;
      existing->len = 0;
    }

    while (totalBytes + len > ICON_CACHE_MAX_BYTES) {
      size_t before = totalBytes;
      evictOne(h, isPinned);
      if (totalBytes == before) break;
    }

    IconCacheEntry* slot = existing;
    if (!slot) {
      for (int i = 0; i < ICON_CACHE_CAP; i++) {
        if (!entries[i].data) {
          slot = &entries[i];
          break;
        }
      }
    }
    if (!slot) {
      evictOne(h, isPinned);
      for (int i = 0; i < ICON_CACHE_CAP; i++) {
        if (!entries[i].data) {
          slot = &entries[i];
          break;
        }
      }
    }
    if (!slot) return nullptr;

    uint8_t* copyBuf = (uint8_t*)malloc(len);
    if (!copyBuf) {
      evictOne(h, isPinned);
      copyBuf = (uint8_t*)malloc(len);
      if (!copyBuf) return nullptr;
    }
    memcpy(copyBuf, src, len);
    strncpy(slot->hash, h, sizeof(slot->hash) - 1);
    slot->hash[sizeof(slot->hash) - 1] = '\0';
    slot->data = copyBuf;
    slot->len = len;
    slot->imgSize = imgSize;
    slot->isCover = isCover;
    slot->lastUsed = ++tick;
    totalBytes += len;
    return slot;
  }
};

struct SlotState {
  bool     active = false;
  bool     isWidget = false;
  bool     isCover = false;
  bool     hasCustomColor = false;
  bool     pressed = false;
  uint32_t color = 0x251a13;
  char     label[64] = {0};
  char     imgHash[16] = {0};
  const uint8_t* jpgData = nullptr; // Points into IconCache entry when cached
  uint16_t jpgLen = 0;
  uint8_t  imgSize = 46;
  uint8_t  spanRole = 0; // 0=normal single tile, 1=strip left, 2=strip middle, 3=strip right
};

inline uint32_t parseHexColor(const char* hex, uint32_t fallback) {
  if (!hex || hex[0] != '#' || strlen(hex) < 7) return fallback;
  return (uint32_t)strtoul(hex + 1, nullptr, 16) & 0xFFFFFF;
}

inline uint32_t blendRgb24(uint32_t c1, uint32_t c2, uint8_t alpha255) {
  uint32_t r1 = (c1 >> 16) & 0xFF, g1 = (c1 >> 8) & 0xFF, b1 = c1 & 0xFF;
  uint32_t r2 = (c2 >> 16) & 0xFF, g2 = (c2 >> 8) & 0xFF, b2 = c2 & 0xFF;
  uint32_t inv = 255 - alpha255;
  uint32_t r = (r1 * inv + r2 * alpha255) / 255;
  uint32_t g = (g1 * inv + g2 * alpha255) / 255;
  uint32_t b = (b1 * inv + b2 * alpha255) / 255;
  return (r << 16) | (g << 8) | b;
}

inline uint32_t brightenRgb24(uint32_t c, int pct) {
  int r = min(255, (int)(((c >> 16) & 0xFF) * (100 + pct) / 100) + 6);
  int g = min(255, (int)(((c >> 8)  & 0xFF) * (100 + pct) / 100) + 6);
  int b = min(255, (int)((c & 0xFF)         * (100 + pct) / 100) + 6);
  return ((uint32_t)r << 16) | ((uint32_t)g << 8) | (uint32_t)b;
}

inline void getSlotRect(int idx0, int& x, int& y) {
  int col = idx0 % GRID_COLS;
  int row = idx0 / GRID_COLS;
  x = PAD_X + col * (TILE_W + GAP_X);
  y = PAD_Y + row * (TILE_H + GAP_Y);
}

inline int hitTestSlot(int32_t tx, int32_t ty) {
  for (int i = 0; i < SLOT_COUNT; i++) {
    int x, y;
    getSlotRect(i, x, y);
    if (tx >= x - 2 && tx <= x + TILE_W + 2 && ty >= y - 2 && ty <= y + TILE_H + 2) {
      return i; // 0..14
    }
  }
  return -1;
}

// Internal single-byte sentinels for UTF-8 symbols missing from 7-bit fonts
static constexpr char SYM_DEG   = '\x01'; // ° (degree)
static constexpr char SYM_DOWN  = '\x02'; // ↓ (download arrow)
static constexpr char SYM_UP    = '\x03'; // ↑ (upload arrow)
static constexpr char SYM_DOT   = '\x04'; // · (middle dot)

inline String normalizeRichLabel(const String& raw) {
  String out;
  out.reserve(raw.length());
  const size_t n = raw.length();
  for (size_t i = 0; i < n; ) {
    uint8_t c = (uint8_t)raw[i];
    if (c < 0x80) {
      if (c >= 0x20 || c == '\n') out += (char)c;
      i += 1;
    } else if (c == 0xC2 && i + 1 < n) {
      uint8_t c2 = (uint8_t)raw[i + 1];
      if (c2 == 0xB0) out += SYM_DEG;       // ° (U+00B0)
      else if (c2 == 0xB7) out += SYM_DOT;  // · (U+00B7)
      else if (c2 == 0xA0) out += ' ';      // NBSP
      i += 2;
    } else if (c == 0xB0) {
      // Raw Latin-1 degree byte fallback
      out += SYM_DEG;
      i += 1;
    } else if (c == 0xE2 && i + 2 < n) {
      uint8_t c2 = (uint8_t)raw[i + 1];
      uint8_t c3 = (uint8_t)raw[i + 2];
      if (c2 == 0x86 && c3 == 0x93) out += SYM_DOWN;      // ↓ (U+2193)
      else if (c2 == 0x86 && c3 == 0x91) out += SYM_UP;   // ↑ (U+2191)
      else if (c2 == 0x80 && (c3 == 0x93 || c3 == 0x94)) out += '-'; // – / -
      else if (c2 == 0x80 && (c3 == 0x98 || c3 == 0x99)) out += '\'';
      else if (c2 == 0x80 && (c3 == 0x9C || c3 == 0x9D)) out += '"';
      else if (c2 == 0x80 && c3 == 0xA6) out += "...";    // …
      else if (c2 == 0x80 && c3 == 0xA2) out += SYM_DOT;  // •
      i += 3;
    } else if ((c & 0xE0) == 0xC0) {
      i += 2;
    } else if ((c & 0xF0) == 0xE0) {
      i += 3;
    } else if ((c & 0xF8) == 0xF0) {
      i += 4;
    } else {
      i += 1;
    }
  }
  return out;
}

inline int richSymbolWidth(char sym, int fh) {
  if (sym == SYM_DEG) {
    int r = max(2, fh / 7);
    return r * 2 + 2;
  }
  if (sym == SYM_DOWN || sym == SYM_UP) {
    return max(7, (fh * 5) / 10);
  }
  if (sym == SYM_DOT) {
    return max(5, fh / 3);
  }
  return 0;
}

inline int measureRichText(LGFX_Sprite& sp, const String& norm) {
  int fh = max(8, (int)sp.fontHeight());
  int total = 0;
  String chunk;
  for (size_t i = 0; i < norm.length(); i++) {
    char ch = norm[i];
    if (ch >= SYM_DEG && ch <= SYM_DOT) {
      if (chunk.length() > 0) {
        total += sp.textWidth(chunk);
        chunk = "";
      }
      total += richSymbolWidth(ch, fh);
    } else {
      chunk += ch;
    }
  }
  if (chunk.length() > 0) {
    total += sp.textWidth(chunk);
  }
  return total;
}

inline String fitRichTextToWidth(LGFX_Sprite& sp, const String& norm, int maxW) {
  if (measureRichText(sp, norm) <= maxW) return norm;
  String s = norm;
  while (s.length() > 1 && measureRichText(sp, s + "...") > maxW) {
    s.remove(s.length() - 1);
  }
  return s + "...";
}

inline void drawRichSymbolAt(LGFX_Sprite& sp, char sym, int x, int topY, int fh, uint32_t col) {
  if (sym == SYM_DEG) {
    int r = max(2, fh / 7);
    int cx = x + r + 1;
    int cy = topY + r + max(1, fh / 10);
    sp.drawCircle(cx, cy, r, col);
    if (fh >= 20) {
      // 1.5px optical weight on large 24px widget numerals
      sp.drawCircle(cx, cy, r - 1, col);
    }
  } else if (sym == SYM_DOWN || sym == SYM_UP) {
    int w = richSymbolWidth(sym, fh);
    int cx = x + w / 2;
    int yTop = topY + max(2, fh / 6);
    int yBot = topY + fh - max(2, fh / 5);
    int arm = max(2, min(4, w / 2 - 1));
    sp.drawFastVLine(cx, yTop, yBot - yTop + 1, col);
    if (sym == SYM_DOWN) {
      sp.drawLine(cx - arm, yBot - arm, cx, yBot, col);
      sp.drawLine(cx + arm, yBot - arm, cx, yBot, col);
    } else {
      sp.drawLine(cx - arm, yTop + arm, cx, yTop, col);
      sp.drawLine(cx + arm, yTop + arm, cx, yTop, col);
    }
  } else if (sym == SYM_DOT) {
    int w = richSymbolWidth(sym, fh);
    int r = (fh >= 18) ? 2 : 1;
    sp.fillCircle(x + w / 2, topY + fh / 2, r, col);
  }
}

inline void drawRichPass(LGFX_Sprite& sp, const String& norm, int startX, int topY, int fh, uint32_t col) {
  sp.setTextDatum(top_left);
  sp.setTextColor(col);
  int x = startX;
  String chunk;
  for (size_t i = 0; i < norm.length(); i++) {
    char ch = norm[i];
    if (ch >= SYM_DEG && ch <= SYM_DOT) {
      if (chunk.length() > 0) {
        sp.drawString(chunk, x, topY);
        x += sp.textWidth(chunk);
        chunk = "";
      }
      drawRichSymbolAt(sp, ch, x, topY, fh, col);
      x += richSymbolWidth(ch, fh);
    } else {
      chunk += ch;
    }
  }
  if (chunk.length() > 0) {
    sp.drawString(chunk, x, topY);
  }
}

inline void drawRichText(
  LGFX_Sprite& sp,
  const String& norm,
  int cx,
  int cy,
  uint32_t fg,
  bool withShadow,
  bool bottomAligned
) {
  int fh = max(8, (int)sp.fontHeight());
  int totalW = measureRichText(sp, norm);
  int startX = cx - totalW / 2;
  int topY = bottomAligned ? (cy - fh) : (cy - fh / 2);
  if (withShadow) {
    drawRichPass(sp, norm, startX + 1, topY + 1, fh, 0x000000);
  }
  drawRichPass(sp, norm, startX, topY, fh, fg);
}

inline void drawDashedRoundBox(LGFX_Sprite& sp, int x, int y, int w, int h, int r, uint32_t color, uint32_t bg) {
  // Subtle dashed outline matching .empty-slot in pad.html
  sp.drawRoundRect(x, y, w, h, r, color);
  // Carve dash gaps along straight edges for a clean dashed aesthetic
  for (int dx = x + r; dx < x + w - r; dx += 8) {
    sp.drawFastHLine(dx + 4, y, 4, bg);
    sp.drawFastHLine(dx + 4, y + h - 1, 4, bg);
  }
  for (int dy = y + r; dy < y + h - r; dy += 8) {
    sp.drawFastVLine(x, dy + 4, 4, bg);
    sp.drawFastVLine(x + w - 1, dy + 4, 4, bg);
  }
}

inline void drawFrameBackground(ZandeckDisplay& tft, const ThemeColors& theme) {
  if (theme.hasWallpaper) return;
  tft.fillScreen(theme.panel);
  tft.drawRoundRect(0, 0, SCREEN_W, SCREEN_H, 10, theme.border);
  tft.drawRoundRect(1, 1, SCREEN_W - 2, SCREEN_H - 2, 9, theme.border);
}

inline void drawSlotTile(ZandeckDisplay& tft, LGFX_Sprite& sp, int idx0, const SlotState& slot, const ThemeColors& theme) {
  static constexpr uint16_t TRANSP_KEY_565 = 0xF81F; // RGB565 pure magenta for 16-bit sprite transparency
  int sx, sy;
  getSlotRect(idx0, sx, sy);

  if (theme.hasWallpaper) {
    sp.fillScreen(TRANSP_KEY_565);
  } else {
    sp.fillScreen(theme.panel);
  }

  if (!slot.active) {
    uint32_t dashCol = blendRgb24(theme.panel, theme.muted, 135);
    tft.setClipRect(sx, sy, TILE_W, TILE_H);
    if (theme.hasWallpaper) {
      drawDashedRoundBox(sp, 1, 1, TILE_W - 2, TILE_H - 2, TILE_R, dashCol, (uint32_t)0xFF00FF);
      sp.pushSprite(&tft, sx, sy, TRANSP_KEY_565);
    } else {
      drawDashedRoundBox(sp, 1, 1, TILE_W - 2, TILE_H - 2, TILE_R, dashCol, theme.panel);
      sp.pushSprite(&tft, sx, sy);
    }
    tft.clearClipRect();
    if (!theme.hasWallpaper && (idx0 % GRID_COLS) < GRID_COLS - 1) {
      tft.fillRect(sx + TILE_W, sy, GAP_X, TILE_H, theme.panel);
    }
    return;
  }

  const bool joinLeft  = (slot.spanRole == 2 || slot.spanRole == 3);
  const bool joinRight = (slot.spanRole == 1 || slot.spanRole == 2) && ((idx0 % GRID_COLS) < GRID_COLS - 1);
  const bool isStrip   = (slot.spanRole > 0);

  // Pressed visual matches .btn:active (scale 0.94, border-color: accent, brightness 1.12)
  const int inset = (slot.pressed && !isStrip) ? 2 : 0;
  const int w = TILE_W - inset * 2;
  const int h = TILE_H - inset * 2;
  const int r = (slot.pressed && !isStrip) ? (TILE_R - 1) : TILE_R;

  uint32_t fillCol = slot.hasCustomColor ? slot.color : theme.surface;
  if (slot.pressed) {
    fillCol = brightenRgb24(fillCol, 12);
  }
  uint32_t borderCol = slot.pressed ? theme.accent : theme.border;

  // Base rounded tile fill (square off joined interior edges for cleanly multi-slot strips)
  sp.fillRoundRect(inset, inset, w, h, r, fillCol);
  if (joinLeft) {
    sp.fillRect(0, inset, r + 2, h, fillCol);
  }
  if (joinRight) {
    sp.fillRect(TILE_W - r - 2, inset, r + 2, h, fillCol);
  }

  // Subtle top inner sheen on normal keys only (never over full-bleed cover/strip artwork)
  if (!slot.isCover && !isStrip) {
    uint32_t sheenCol = blendRgb24(fillCol, 0xFFFFFF, 18);
    int sheenX0 = inset + r;
    int sheenX1 = TILE_W - inset - r;
    if (sheenX1 > sheenX0) {
      sp.drawFastHLine(sheenX0, inset + 1, sheenX1 - sheenX0, sheenCol);
    }
  }

  String lbl = normalizeRichLabel(String(slot.label));
  lbl.trim();
  const bool hasLabel = lbl.length() > 0;
  const int nlPos = lbl.indexOf('\n');
  const bool isMultiline = (nlPos >= 0);
  const bool hasImage = (slot.jpgData != nullptr && slot.jpgLen > 0);

  // Draw icon or full-bleed cover artwork
  if (hasImage) {
    if (slot.isCover) {
      const int jpgW = joinRight ? (TILE_W + GAP_X) : TILE_W;
      sp.drawJpg(slot.jpgData, slot.jpgLen, 0, 0, jpgW, TILE_H);
      // Mask outer unjoined corners with exact TILE_R=12 quarter-circle radius matching normal buttons
      const int cr = TILE_R;
      const int cr2 = cr * cr;
      for (int py = 0; py < cr; py++) {
        int dy = cr - py;
        for (int px = 0; px < cr; px++) {
          int dx = cr - px;
          if (dx * dx + dy * dy > cr2) {
            if (!joinLeft) {
              if (theme.hasWallpaper) {
                sp.drawPixel(px, py, TRANSP_KEY_565);
                sp.drawPixel(px, TILE_H - 1 - py, TRANSP_KEY_565);
              } else {
                sp.drawPixel(px, py, theme.panel);
                sp.drawPixel(px, TILE_H - 1 - py, theme.panel);
              }
            }
            if (!joinRight) {
              if (theme.hasWallpaper) {
                sp.drawPixel(TILE_W - 1 - px, py, TRANSP_KEY_565);
                sp.drawPixel(TILE_W - 1 - px, TILE_H - 1 - py, TRANSP_KEY_565);
              } else {
                sp.drawPixel(TILE_W - 1 - px, py, theme.panel);
                sp.drawPixel(TILE_W - 1 - px, TILE_H - 1 - py, theme.panel);
              }
            }
          }
        }
      }
    } else {
      int sz = slot.imgSize > 0 ? slot.imgSize : 52;
      int ix = (TILE_W - sz) / 2;
      int iy;
      if (!hasLabel) {
        iy = (TILE_H - sz) / 2;
      } else if (isMultiline) {
        iy = inset + 4;
      } else if (slot.isWidget) {
        iy = inset + 5;
      } else {
        iy = inset + 6;
      }
      sp.drawJpg(slot.jpgData, slot.jpgLen, ix, iy, sz, sz);
    }
  }

  // Only draw accent outline when a key is actively pressed (clean borderless grid at rest)
  if (slot.pressed && !isStrip) {
    sp.drawRoundRect(inset, inset, w, h, r, borderCol);
    sp.drawRoundRect(inset + 1, inset + 1, w - 2, h - 2, r - 1, borderCol);
  }

  // Label rendering - clean proportional DejaVu sans-serif matching desktop UI
  if (hasLabel) {
    const int maxTextW = w - 10;
    const bool useShadow = slot.isCover;
    sp.setTextSize(1.0f, 1.0f);

    if (isMultiline) {
      String line1 = lbl.substring(0, nlPos);
      String line2 = lbl.substring(nlPos + 1);
      line2.replace("\n", " ");
      line1.trim();
      line2.trim();

      if (slot.isWidget && !hasImage) {
        // Big centered two-line widget readout (e.g. "↓ 12.4\n↑ 1.2")
        sp.setFont(&fonts::DejaVu18);
        if (measureRichText(sp, line1) > maxTextW) {
          sp.setFont(&fonts::DejaVu12);
        }
        drawRichText(sp, fitRichTextToWidth(sp, line1, maxTextW), TILE_W / 2, TILE_H / 2 - 11, theme.text, useShadow, false);

        sp.setFont(&fonts::DejaVu12);
        uint32_t subCol = blendRgb24(theme.text, fillCol, 55);
        drawRichText(sp, fitRichTextToWidth(sp, line2, maxTextW), TILE_W / 2, TILE_H / 2 + 12, subCol, useShadow, false);
      } else {
        // Bottom-anchored two-line label beneath icon (auto-step to DejaVu9 so long labels never cut off)
        sp.setFont(&fonts::DejaVu12);
        if (measureRichText(sp, line1) > maxTextW || measureRichText(sp, line2) > maxTextW) {
          sp.setFont(&fonts::DejaVu9);
          drawRichText(sp, fitRichTextToWidth(sp, line1, maxTextW), TILE_W / 2, TILE_H - inset - 18, theme.text, useShadow, true);
          uint32_t subCol = blendRgb24(theme.text, fillCol, 70);
          drawRichText(sp, fitRichTextToWidth(sp, line2, maxTextW), TILE_W / 2, TILE_H - inset - 6, subCol, useShadow, true);
        } else {
          drawRichText(sp, fitRichTextToWidth(sp, line1, maxTextW), TILE_W / 2, TILE_H - inset - 21, theme.text, useShadow, true);
          uint32_t subCol = blendRgb24(theme.text, fillCol, 85);
          drawRichText(sp, fitRichTextToWidth(sp, line2, maxTextW), TILE_W / 2, TILE_H - inset - 6, subCol, useShadow, true);
        }
      }
    } else {
      if (slot.isWidget && !hasImage) {
        // Large centered single-line widget value (e.g. "48°C", "42%", "10:45")
        sp.setFont(&fonts::DejaVu24);
        if (measureRichText(sp, lbl) > maxTextW) {
          sp.setFont(&fonts::DejaVu18);
        }
        if (measureRichText(sp, lbl) > maxTextW) {
          sp.setFont(&fonts::DejaVu12);
        }
        drawRichText(sp, fitRichTextToWidth(sp, lbl, maxTextW), TILE_W / 2, TILE_H / 2, theme.text, useShadow, false);
      } else if (slot.isWidget && hasImage && !slot.isCover) {
        // Widget with icon: bottom-anchored readout
        sp.setFont(&fonts::DejaVu18);
        if (measureRichText(sp, lbl) > maxTextW) {
          sp.setFont(&fonts::DejaVu12);
        }
        drawRichText(sp, fitRichTextToWidth(sp, lbl, maxTextW), TILE_W / 2, TILE_H - inset - 7, theme.text, useShadow, true);
      } else {
        // Standard key or cover artwork label at bottom
        sp.setFont(&fonts::DejaVu12);
        drawRichText(sp, fitRichTextToWidth(sp, lbl, maxTextW), TILE_W / 2, TILE_H - inset - 8, theme.text, useShadow, true);
      }
    }
  }

  const int drawW = (joinRight && slot.isCover) ? (TILE_W + GAP_X) : TILE_W;
  tft.setClipRect(sx, sy, drawW, TILE_H);
  if (theme.hasWallpaper) {
    sp.pushSprite(&tft, sx, sy, TRANSP_KEY_565);
  } else {
    sp.pushSprite(&tft, sx, sy);
  }
  tft.clearClipRect();

  // 8px horizontal bridge for non-cover joined tiles (cover tiles already painted their 8px gap above)
  if ((idx0 % GRID_COLS) < GRID_COLS - 1) {
    if (joinRight) {
      if (!slot.isCover) {
        tft.fillRect(sx + TILE_W, sy, GAP_X, TILE_H, fillCol);
      }
    } else if (!theme.hasWallpaper) {
      tft.fillRect(sx + TILE_W, sy, GAP_X, TILE_H, theme.panel);
    }
  }
}

inline void drawSplashScreen(ZandeckDisplay& tft, const ThemeColors& theme, const char* subtitle) {
  drawFrameBackground(tft, theme);

  // Centered brand badge
  const int cardW = 330, cardH = 152;
  const int cx = (SCREEN_W - cardW) / 2;
  const int cy = (SCREEN_H - cardH) / 2;
  tft.fillRoundRect(cx, cy, cardW, cardH, 14, theme.surface);
  tft.drawRoundRect(cx, cy, cardW, cardH, 14, theme.border);
  tft.drawRoundRect(cx + 1, cy + 1, cardW - 2, cardH - 2, 13, theme.border);

  // Accent bar
  tft.fillRoundRect(cx + 125, cy + 20, 80, 5, 2, theme.accent);

  tft.setTextDatum(middle_center);
  tft.setFont(&fonts::DejaVu24);
  tft.setTextColor(theme.text, theme.surface);
  tft.drawString("ZANDECK", SCREEN_W / 2, cy + 56);

  tft.setFont(&fonts::DejaVu12);
  tft.setTextColor(theme.muted, theme.surface);
  tft.drawString(subtitle, SCREEN_W / 2, cy + 94);

  String info = String(ZANDECK_BOARD_NAME) + "  |  3.5\" " + tft.driverName() + "  |  v" + ZANDECK_FW_VERSION;
  tft.setFont(&fonts::DejaVu12);
  tft.setTextColor(theme.muted, theme.surface);
  tft.drawString(info, SCREEN_W / 2, cy + 126);
}
