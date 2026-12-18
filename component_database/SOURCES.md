# 后续从哪里补充器件

公开入口及GitHub仓库元数据核查日期：2026-10-30。机器可读版本和提交SHA见 [sources.json](sources.json)，模型候选见 [candidates.json](candidates.json)。优先级1最先处理，3延后；这是接入建议，不是行为验收结果。

## 第一类：可直接追踪Wokwi模型的来源

| 来源 | 可以补什么 | 接入时核查 |
|---|---|---|
| [Wokwi支持目录](https://docs.wokwi.com/getting-started/supported-hardware)及[wokwi-docs](https://github.com/wokwi/wokwi-docs) | 内置器件类型、引脚、属性、协议说明 | 固定源版本；上游新增不代表本项目已完成板型适配和验收 |
| [wokwi-boards](https://github.com/wokwi/wokwi-boards) | 开发板精确引脚和映射 | 与PlatformIO板型/框架核对；不将板图等同完整SoC模拟器 |
| [官方社区示例索引](https://docs.wokwi.com/chips-api/getting-started#chip-examples) | LM75A、PCA9685、EEPROM等线索 | 每个示例分别追踪源码、作者、许可和可复现工程 |
| [Dlloydev PWM](https://github.com/Dlloydev/Wokwi-Chip-PWM) / [Scope](https://github.com/Dlloydev/Wokwi-Chip-Scope) | 信号发生器和观测工具；另有去抖/绘图等系列仓库可继续发现 | 源码、引脚定义、固定发布包及哈希；先验证PWM输出，再验证示波器读数 |
| [venusz/at24cxx-chip](https://github.com/venusz/at24cxx-chip) | AT24CXX I2C EEPROM行为模型、测试工程 | 容量、地址宽度、页写行为、构建及数据保持范围 |
| [drf5n L298N](https://github.com/drf5n/Wokwi-Chip-L298N) / [TB6612FNG](https://github.com/drf5n/Wokwi-Chip-TB6612FNG) | 双H桥控制模型 | 已知失败发布版本应避开；验证使能、方向、PWM及制动，不将图形视为电气精度证据 |
| [SergioGasquez/wokwi-shtc3](https://github.com/SergioGasquez/wokwi-shtc3) | Rust SHTC3模型与示例 | 当前API未识别仓库许可，先读源码许可；核查Rust依赖及命令/CRC行为 |
| [georgik/wokwi-custom-chips](https://github.com/georgik/wokwi-custom-chips) | 当前主要为A3144霍尔模型及多器件组织模板 | 许可未明确；README中电压/引脚描述须与原厂资料另行核对，不能直接作为规格入库 |

首批建议顺序：PWM → AT24CXX → Scope或双H桥。SHTC3/A3144保留为待许可及技术审阅候选。当前只记录链接与源版本，没有复制第三方源码、二进制或添加器件到用户工程。

Wokwi VS Code自定义模型需要配套JSON和WASM及工程注册；只有JSON时继续是草稿。构建模型可使用独立编译工具链或上游发布资产，不恢复Wokwi CLI云仿真前置依赖。参见[官方模型构建](https://docs.wokwi.com/guides/custom-chips-to-wasm)和[配置说明](https://docs.wokwi.com/vscode/project-config#custom-chips)。

## 第二类：器件知识、模块资料和固件驱动

| 来源 | 用途 | 边界 |
|---|---|---|
| [ESP Component Registry](https://components.espressif.com/) | ESP-IDF驱动、BSP及示例 | 固定组件/IDF版本，核对目标；驱动不是模拟器行为模型 |
| [Adafruit Sensor](https://github.com/adafruit/Adafruit_Sensor)及[Learning System](https://learn.adafruit.com/) | 驱动索引、模块教程、接线 | 进入具体型号驱动库；Arduino与ESP-IDF框架适配分开检查 |
| [Seeed Wiki](https://wiki.seeedstudio.com/) | Grove等模块接线、原理图、示例 | 按模块SKU/版本记录，引脚不能套用裸芯片 |
| 原厂产品页，例如[Bosch BME280](https://www.bosch-sensortec.com/en/products/environmental-sensors/humidity-sensors-bme280)、[TI ADS1115](https://www.ti.com/product/ADS1115) | 电压、协议、寄存器、时序、复位默认值 | 原始规格优先，记录文档版本和页/表；不推定这些型号已有兼容仿真模型 |

此类资料可以先补充到知识档案，但不自动成为“可运行器件”。不批量复制数据手册全文，按所需规格保存事实及来源引用。

## 第三类：CAD资产及数据库结构参考

| 来源 | 可以补什么 | 边界 |
|---|---|---|
| [PartReel](https://github.com/mingyo186/partreel/tree/727317920912f655720376db0d4dfe6ed7aa06bd) | 一器件一份meta、来源记录、索引/检查机制；符号/封装/3D | 代码、自产资产、导入资产的许可分别保留；不能从3D外形自动推出仿真行为 |
| [KiCad官方库](https://www.kicad.org/libraries/) | 原理图符号、封装、3D资源入口 | 逐项核对原许可和引脚编号；原理图电气类型不等于协议模型 |
| [SparkFun KiCad库](https://github.com/sparkfun/SparkFun-KiCad-Libraries) | 符号、封装、3D | 上游README声明CC-BY-4.0；未来导入应归档固定版本声明及修改列表 |
| [CERN KiCad Libraries](https://gitlab.com/ohwr/cern-kicad-libs) | 数据库与符号/封装映射方法 | 本次仅核查入口；实际引入前核查目标版本与逐文件许可，不套用PartReel的历史导入版本 |

## 每项真正入库时应保留的内容

1. 器件/模块的准确身份、接口、引脚、电气约束及对应来源章节。
2. 来源URL、不可变版本或提交、获取日期、原文件路径、SHA256、原许可及归属。
3. 知识、CAD、固件驱动、仿真行为模型分别登记；缺失保持未知。
4. 结构检查、模型编译、协议/边界行为、图形观察和实物结果分别记录，关联实际资产版本与测试固件。

发现模型 → 候选登记 → 许可/来源/技术审阅 → 固定资产 → 检查与独立运行 → 归档证据 → 再决定接入主流程。主线路线和验收状态只在[路线图](../docs/planning/Hardware_CLAW2_Roadmap.md)维护。
