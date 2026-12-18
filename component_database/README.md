# 器件数据库

创建：2026-10-30。位于主线 `project_claw2`，借鉴 [PartReel](https://github.com/mingyo186/partreel/tree/727317920912f655720376db0d4dfe6ed7aa06bd) 的“一器件一份元数据、来源追踪、独立检查、生成索引”。本版是可离线检查和搜索的文件式数据库。

已从项目现有 `configs/hardware_catalog.json` 导入 **70项基线：15块板、55项器件/工具**；其中65项有引脚，5项继续标为缺失。导入的是现有公开目录元数据，不是新增70个行为模型。另登记 **20个补充来源、7个待核查社区模型候选**。

## 文件组织

| 位置 | 内容 |
|---|---|
| `parts/<id>/meta.json` | 器件身份、原目录定义、来源、许可、模型类别、分项验证状态 |
| [index.json](index.json) | 从器件记录生成的搜索索引，包含每份元数据及来源清单的SHA256 |
| [sources.json](sources.json) | 可持续补充的来源、优先级、当前观察版本、许可声明和接入注意事项 |
| [candidates.json](candidates.json) | 待核查模型，独立于正式记录，不提供给运行流程使用 |
| [SOURCES.md](SOURCES.md) | 人可读的来源说明及建议顺序 |
| [schemas](schemas/) | JSON Schema，校验器使用已锁定的jsonschema依赖 |
| [validation](validation/README.md) | 独立验证能力补充表，分别登记固件/模拟/物理设计前提，不修改原70项档案 |
| [reference_circuits](reference_circuits/) | 版本化参考电路候选、适用条件、验证块与源文件哈希 |
| `snapshots/<SHA256>.json` | 导入的公开目录原始字节快照，可独立复核哈希及原定义 |
| `incoming/<快照SHA256>/<id>.json` | 后续目录变化的待合并提案，首次出现变化时由导入器创建 |

工具在 [scripts/component_database.py](../scripts/component_database.py)。原始网络调查回执位于忽略入库的 `.local/component-database-research/`；数据库中仅保存公开来源的必要版本元数据，不带私人会话、凭据和本机绝对路径。

## 使用

在 `project_claw2` 根目录执行：

```powershell
.\.venv\Scripts\python.exe scripts/component_database.py validate
.\.venv\Scripts\python.exe scripts/component_database.py search DHT22
.\.venv\Scripts\python.exe scripts/component_database.py show wokwi-dht22
.\.venv\Scripts\python.exe scripts/component_database.py search EEPROM --include-candidates
```

从现有目录补充新条目、或编辑元数据后重建索引：

```powershell
.\.venv\Scripts\python.exe scripts/component_database.py import-catalog
.\.venv\Scripts\python.exe scripts/component_database.py build-index
.\.venv\Scripts\python.exe scripts/component_database.py validate
```

导入器保留已有条目。上游同ID定义变化时，写入 `incoming/`，不覆盖手工补充的规格、引用和验收。合并需要检查变更并更新证据；删除上游条目也不会自动删除本地档案。当前CLI不抓网络、不下载或执行第三方模型。

## 元数据含义

- `identity` 区分开发板、裸芯片、模块、分立器件和虚拟仪器；原目录不能确定形态时记录 `unspecified`。不能仅按型号名称认定模块与裸芯片引脚相同。
- `definition` 保留导入时的原目录条目，包括精确引脚、属性、引脚映射和已有构建配置。
- `provenance` 记录本地公开快照的路径、SHA256、原检查日期和导入日期。原快照未固定上游版本，`upstream_revision=null`；新观察的源仓库HEAD不能追认成旧快照的来源。
- `source_ids` 和 `references` 连接来源与文档；未来补规格时应引用具体数据手册版本及页/表/章节。
- `assets` 区分内置模型、JSON-only、自定义WASM、仅知识。当前70项为官方内置类型引用；未复制Wokwi引擎实现。
- `verification` 分别记录引脚、电气、模型、构建、仿真和实物。`recorded` 仅表示目录记录存在；`passed` 必须附证据，并不自动使其他维度通过。元数据检查不能证明电气或行为正确。
- `license` 的未知值保留未知。来源仓库MIT声明不自动覆盖其中所有器件资产，也不覆盖数据手册；按具体文件保存原许可和归属。

候选的 `runtime_available=false`、`assets_imported=false` 是明确边界。存在行为源码或WASM发布包不代表经过本机验证；用户的硬件、接线确认与工程门禁仍由原后端管理。

## 与当前页面的关系

现有页面/Agent继续使用 `configs/hardware_catalog.json` 和工程自定义库。原数据库尚未接入页面搜索，也未让社区模型候选进入运行链路。2026-11-18新增的独立能力表已接入硬件方案Agent的只读查询和提案预检；原70项档案、索引和原schema保持不变。预检不将物理料号自动加入Wokwi目录。后续阶段和验收统一见[主线路线图](../docs/planning/Hardware_CLAW2_Roadmap.md)。

本次验证范围是导入、JSON Schema、引用、哈希、搜索与刷新保留行为。未为7个候选执行模型编译、Wokwi仿真或实物验证。
