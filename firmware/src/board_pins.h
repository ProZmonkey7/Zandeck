#pragma once
#include <LovyanGFX.hpp>

// Zandeck Hardware Pinouts - 3.5" SPI ILI9488 (480x320) + XPT2046 Touch
// IMPORTANT WIRING NOTE FOR RED 3.5" ILI9488 SPI MODULES:
//   - Share SCK with T_CLK, and SDI(MOSI) with T_DIN.
//   - Connect T_DO to PIN_TFT_MISO.
//   - LEAVE LCD SDO(MISO) DISCONNECTED! (ILI9488 does not tri-state SDO,
//     which blocks XPT2046 touch readings if wired together.)
//   - T_IRQ is not required (touch is polled cleanly at 60 Hz).

#if defined(ZANDECK_BOARD_RP2040)
  // Waveshare RP2040-Zero: Dual hardware SPI buses - zero Y-wires needed
  // Uses ONLY the two main 9-pin breadboard side headers (no bottom pads).
  // Display on SPI0 (host 0), Touch on dedicated SPI1 (host 1).
  #define ZANDECK_SPI_HOST       0    // SPI0
  #define PIN_TFT_SCK            2    // GP2 (SPI0 SCK)
  #define PIN_TFT_MOSI           3    // GP3 (SPI0 TX)
  #define PIN_TFT_MISO           -1   // LCD SDO left unconnected
  #define PIN_TFT_CS             5    // GP5
  #define PIN_TFT_DC             28   // GP28
  #define PIN_TFT_RST            1    // GP1
  #define PIN_TFT_BL             4    // GP4 (PWM backlight brightness)

  #define ZANDECK_TOUCH_SPI_HOST 1    // SPI1
  #define PIN_TOUCH_SCK          14   // GP14 (SPI1 SCK) -> T_CLK
  #define PIN_TOUCH_MOSI         15   // GP15 (SPI1 TX)  -> T_DIN
  #define PIN_TOUCH_MISO         8    // GP8  (SPI1 RX)  -> T_DO
  #define PIN_TOUCH_CS           26   // GP26            -> T_CS
  #define ZANDECK_BUS_SHARED     false

#elif defined(ZANDECK_BOARD_WROOM)
  // ESP32-WROOM-32: Dual hardware SPI buses - zero Y-wires needed
  // Display on VSPI (SPI3), Touch on dedicated HSPI (SPI2).
  // All pins avoid strapping pins (0, 2, 12, 15) and internal flash (6-11).
  #define ZANDECK_SPI_HOST       VSPI_HOST
  #define PIN_TFT_SCK            18
  #define PIN_TFT_MOSI           23
  #define PIN_TFT_MISO           -1   // LCD SDO left unconnected
  #define PIN_TFT_CS             5
  #define PIN_TFT_DC             21
  #define PIN_TFT_RST            22
  #define PIN_TFT_BL             4    // PWM backlight brightness

  #define ZANDECK_TOUCH_SPI_HOST HSPI_HOST
  #define PIN_TOUCH_SCK          25   // Straight F-F wire to T_CLK
  #define PIN_TOUCH_MOSI         26   // Straight F-F wire to T_DIN
  #define PIN_TOUCH_MISO         33   // Straight F-F wire to T_DO
  #define PIN_TOUCH_CS           27   // Straight F-F wire to T_CS
  #define ZANDECK_BUS_SHARED     false

#elif defined(ZANDECK_BOARD_CYD28)
  #define ZANDECK_SPI_HOST       HSPI_HOST
  #define PIN_TFT_SCK            14
  #define PIN_TFT_MOSI           13
  #define PIN_TFT_MISO           12
  #define PIN_TFT_CS             15
  #define PIN_TFT_DC             2
  #define PIN_TFT_RST            -1
  #define PIN_TFT_BL             21

  #define ZANDECK_TOUCH_SPI_HOST VSPI_HOST
  #define PIN_TOUCH_SCK          25
  #define PIN_TOUCH_MOSI         32
  #define PIN_TOUCH_MISO         39
  #define PIN_TOUCH_CS           33
  #define ZANDECK_BUS_SHARED     false

#elif defined(ZANDECK_BOARD_GUITION43)
  #define ZANDECK_SPI_HOST       SPI2_HOST
  #define PIN_TFT_SCK            47
  #define PIN_TFT_MOSI           21
  #define PIN_TFT_MISO           48
  #define PIN_TFT_CS             45
  #define PIN_TFT_DC             -1
  #define PIN_TFT_RST            -1
  #define PIN_TFT_BL             1

  #define PIN_TOUCH_SDA          8
  #define PIN_TOUCH_SCL          4
  #define PIN_TOUCH_INT          3
  #define PIN_TOUCH_RST          38
  #define PIN_TOUCH_SCK          -1
  #define PIN_TOUCH_MOSI         -1
  #define PIN_TOUCH_MISO         -1
  #define PIN_TOUCH_CS           -1
  #define ZANDECK_BUS_SHARED     false

#elif defined(ZANDECK_BOARD_S2)
  // ESP32-S2 (FSPI / SPI2 - contiguous GPIO 7-14, avoids USB 19-20 & flash 26-32)
  #define ZANDECK_SPI_HOST       SPI2_HOST
  #define PIN_TFT_SCK            12
  #define PIN_TFT_MOSI           11
  #define PIN_TFT_MISO           13   // Wire to T_DO ONLY (leave LCD SDO unconnected)
  #define PIN_TFT_CS             10
  #define PIN_TFT_DC             9
  #define PIN_TFT_RST            8
  #define PIN_TFT_BL             7    // PWM backlight brightness

  #define ZANDECK_TOUCH_SPI_HOST SPI2_HOST
  #define PIN_TOUCH_SCK          PIN_TFT_SCK
  #define PIN_TOUCH_MOSI         PIN_TFT_MOSI
  #define PIN_TOUCH_MISO         PIN_TFT_MISO
  #define PIN_TOUCH_CS           14
  #define ZANDECK_BUS_SHARED     true

#else
  // ESP32-S3 (FSPI / SPI2 - contiguous GPIO 7-14, avoids USB 19-20 & Octal PSRAM 33-37)
  #define ZANDECK_SPI_HOST       SPI2_HOST
  #define PIN_TFT_SCK            12
  #define PIN_TFT_MOSI           11
  #define PIN_TFT_MISO           13   // Wire to T_DO ONLY (leave LCD SDO unconnected)
  #define PIN_TFT_CS             10
  #define PIN_TFT_DC             9
  #define PIN_TFT_RST            8
  #define PIN_TFT_BL             7    // PWM backlight brightness

  #define ZANDECK_TOUCH_SPI_HOST SPI2_HOST
  #define PIN_TOUCH_SCK          PIN_TFT_SCK
  #define PIN_TOUCH_MOSI         PIN_TFT_MOSI
  #define PIN_TOUCH_MISO         PIN_TFT_MISO
  #define PIN_TOUCH_CS           14
  #define ZANDECK_BUS_SHARED     true
#endif

#ifndef ZANDECK_BOARD_NAME
  #define ZANDECK_BOARD_NAME "ESP32-S3"
#endif

#ifndef ZANDECK_FW_VERSION
  #define ZANDECK_FW_VERSION "1.0.0"
#endif

enum ZandeckDriverId : uint8_t {
  DRV_ILI9488 = 0,
  DRV_ST7796  = 1,
  DRV_ILI9486 = 2,
};

class ZandeckDisplay : public lgfx::LGFX_Device {
#if defined(ZANDECK_BOARD_CYD28)
  lgfx::Panel_ILI9341  _panel_ili9341;
  lgfx::Panel_ST7789   _panel_st7789;
  lgfx::Bus_SPI        _bus;
  lgfx::Light_PWM      _light;
  lgfx::Touch_XPT2046  _touch;
#elif defined(ZANDECK_BOARD_GUITION43)
  lgfx::Panel_NV3041A  _panel_nv3041a;
  lgfx::Bus_SPI        _bus;
  lgfx::Light_PWM      _light;
  lgfx::Touch_GT911    _touch;
#else
  lgfx::Panel_ILI9488  _panel_ili9488;
  lgfx::Panel_ST7796   _panel_st7796;
  lgfx::Panel_ILI9486  _panel_ili9486;
  lgfx::Bus_SPI        _bus;
  lgfx::Light_PWM      _light;
  lgfx::Touch_XPT2046  _touch;
#endif
  uint8_t              _driverId = DRV_ILI9488;
  bool                 _invert   = false;

  template <typename PanelT>
  void configurePanel(PanelT& panel, bool invertColors) {
    auto cfg = panel.config();
    cfg.pin_cs           = PIN_TFT_CS;
    cfg.pin_rst          = PIN_TFT_RST;
    cfg.pin_busy         = -1;
#if defined(ZANDECK_BOARD_CYD28)
    cfg.memory_width     = 240;
    cfg.memory_height    = 320;
    cfg.panel_width      = 240;
    cfg.panel_height     = 320;
    cfg.readable         = true;
#elif defined(ZANDECK_BOARD_GUITION43)
    cfg.memory_width     = 480;
    cfg.memory_height    = 272;
    cfg.panel_width      = 480;
    cfg.panel_height     = 272;
    cfg.readable         = false;
#else
    cfg.memory_width     = 320;
    cfg.memory_height    = 480;
    cfg.panel_width      = 320;
    cfg.panel_height     = 480;
    cfg.readable         = false;  // LCD SDO left disconnected
#endif
    cfg.offset_x         = 0;
    cfg.offset_y         = 0;
    cfg.offset_rotation  = 0;
    cfg.dummy_read_pixel = 8;
    cfg.dummy_read_bits  = 1;
    cfg.invert           = invertColors;
    cfg.rgb_order        = false;
    cfg.dlen_16bit       = false;
    cfg.bus_shared       = ZANDECK_BUS_SHARED;
    panel.config(cfg);
    panel.setBus(&_bus);
    panel.setLight(&_light);
    panel.setTouch(&_touch);
  }

public:
  ZandeckDisplay() {
    {
      auto cfg = _bus.config();
      cfg.spi_host    = ZANDECK_SPI_HOST;
      cfg.spi_mode    = 0;
#if defined(ZANDECK_BOARD_RP2040)
      cfg.freq_write  = 30000000;
      cfg.freq_read   = 8000000;
#elif defined(ZANDECK_BOARD_GUITION43)
      cfg.freq_write  = 40000000;
      cfg.freq_read   = 16000000;
      cfg.spi_3wire   = false;
      cfg.use_lock    = true;
      cfg.dma_channel = SPI_DMA_CH_AUTO;
#else
      cfg.freq_write  = 36000000;
      cfg.freq_read   = 16000000;
      cfg.spi_3wire   = false;
      cfg.use_lock    = true;
      cfg.dma_channel = SPI_DMA_CH_AUTO;
#endif
      cfg.pin_sclk    = PIN_TFT_SCK;
      cfg.pin_mosi    = PIN_TFT_MOSI;
      cfg.pin_miso    = PIN_TFT_MISO;
      cfg.pin_dc      = PIN_TFT_DC;
      _bus.config(cfg);
    }

    {
      auto cfg = _light.config();
      cfg.pin_bl      = PIN_TFT_BL;
      cfg.invert      = false;
#if defined(ZANDECK_BOARD_RP2040)
      cfg.freq        = 1200;
#else
      cfg.freq        = 44100;
      cfg.pwm_channel = 7;
#endif
      _light.config(cfg);
    }

    {
      auto cfg = _touch.config();
#if defined(ZANDECK_BOARD_GUITION43)
      cfg.x_min           = 0;
      cfg.x_max           = 479;
      cfg.y_min           = 0;
      cfg.y_max           = 271;
      cfg.i2c_port        = 0;
      cfg.i2c_addr        = 0x5D;
      cfg.pin_sda         = PIN_TOUCH_SDA;
      cfg.pin_scl         = PIN_TOUCH_SCL;
      cfg.pin_int         = PIN_TOUCH_INT;
      cfg.pin_rst         = PIN_TOUCH_RST;
      cfg.freq            = 400000;
      cfg.offset_rotation = 0;
#else
      cfg.x_min           = 240;
      cfg.x_max           = 3850;
      cfg.y_min           = 240;
      cfg.y_max           = 3850;
      cfg.pin_int         = -1;
      cfg.bus_shared      = ZANDECK_BUS_SHARED;
      cfg.offset_rotation = 0;
      cfg.spi_host        = ZANDECK_TOUCH_SPI_HOST;
      cfg.freq            = 2500000;
      cfg.pin_sclk        = PIN_TOUCH_SCK;
      cfg.pin_mosi        = PIN_TOUCH_MOSI;
      cfg.pin_miso        = PIN_TOUCH_MISO;
      cfg.pin_cs          = PIN_TOUCH_CS;
#endif
      _touch.config(cfg);
    }

    selectDriver(DRV_ILI9488, false);
  }

  void selectDriver(uint8_t driverId, bool invertColors = false) {
    if (driverId > DRV_ILI9486) driverId = DRV_ILI9488;
    _driverId = driverId;
    _invert   = invertColors;
#if defined(ZANDECK_BOARD_CYD28)
    if (driverId == DRV_ST7796) {
      configurePanel(_panel_st7789, invertColors);
      setPanel(&_panel_st7789);
    } else {
      configurePanel(_panel_ili9341, invertColors);
      setPanel(&_panel_ili9341);
    }
#elif defined(ZANDECK_BOARD_GUITION43)
    configurePanel(_panel_nv3041a, invertColors);
    setPanel(&_panel_nv3041a);
#else
    if (driverId == DRV_ST7796) {
      configurePanel(_panel_st7796, invertColors);
      setPanel(&_panel_st7796);
    } else if (driverId == DRV_ILI9486) {
      configurePanel(_panel_ili9486, invertColors);
      setPanel(&_panel_ili9486);
    } else {
      configurePanel(_panel_ili9488, invertColors);
      setPanel(&_panel_ili9488);
    }
#endif
  }

  uint8_t driverId() const { return _driverId; }
  bool isInverted() const { return _invert; }

  const char* driverName() const {
#if defined(ZANDECK_BOARD_CYD28)
    return (_driverId == DRV_ST7796) ? "ST7789" : "ILI9341";
#elif defined(ZANDECK_BOARD_GUITION43)
    return "NV3041A";
#else
    if (_driverId == DRV_ST7796)  return "ST7796";
    if (_driverId == DRV_ILI9486) return "ILI9486";
    return "ILI9488";
#endif
  }
};
