# 第三方组件与版权声明 (Third-Party Notices)

本仓库的自研工具链、C 积木库、硬件档案、测试用例与文档（`tools/`、`modules/`、`knowledge/`、`bionic/`、`tests/`、`scripts/`、`docs/`）采用 **MIT License** 开源（见根目录 `LICENSE`）。以下第三方组件或引用资源遵循各自原许可：

1. **STM32F10x Standard Peripheral Library (SPL) & ARM CMSIS**
   - 位置：`templates/f103c8-spl/Library/`、`templates/f103c8-spl/Start/`
   - 版权归属：STMicroelectronics / ARM Limited
   - 说明：受原厂标准外设库与 CMSIS 许可协议约束，不适用本项目 MIT License。

2. **SSD1306 软件 I²C OLED 基础驱动与字库**
   - 位置：`templates/f103c8-spl/Hardware/OLED*.c`、`OLED*.h`、`OLED_Font.h`
   - 说明：基于社区开源教学驱动适配整理。

3. **未内置但文档提及的第三方资源**
   - **ST 官方芯片手册 PDF**（`DS5319` / `RM0008` / `ES096` / `PM0056` / `PM0075` / `UM0427`）：版权归 STMicroelectronics 所有，本仓库仅提供官网下载索引（见 `knowledge/official/README.md`）。
   - **SerialWeb 网页串口调试工具**：推荐作为离线串口助手搭配使用，其源码由 `Conductance-lab` 以 **AGPL-3.0** 协议开源，本仓库未包含其代码。
