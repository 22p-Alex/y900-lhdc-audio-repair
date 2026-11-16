# Y900 ColorOS LHDC 音频修复

> **状态：实机验证收尾中，尚不是最终发布版本。**
>
> 已确认软件 A2DP 的 LHDC 链路可以正常工作，也已完成一次开机后的实际 LHDC 播放。随后在“开机或重新启用模块后立即继续播放”的完整流程中发现了新的重连时序问题；模块的等待与重试逻辑仍在修改和验证。仓库暂不提供可直接分发的最终安装包。

这是针对 Y900（TB522FU）移植 ColorOS 17 后，LHDC 播放出现无声、中断或明显电流声的修复工程。测试耳机为 OPPO Enco X3，运行环境为 KernelSU。

AAC 原路径正常，打开 LHDC 后异常。这个现象不等同于“蓝牙芯片不支持 LHDC”：设备已经实际协商并播放过 LHDC V5，问题位于移植 ROM 的音频输出选择和软件 A2DP 数据提交边界。

## 问题表现

| 路径 | 修复前表现 |
|---|---|
| AAC + A2DP 硬件卸载 | 正常，没有电流声 |
| LHDC + A2DP 硬件卸载 | 无声或播放中断 |
| AAC / LHDC + 软件 A2DP | 无声、中断或明显电流声 |
| 软件 AAC，仅关闭音效 | 仍有电流声或明显失真 |

关闭硬件卸载后，系统仍可能连接到 primary/QTI 的硬件 A2DP 输出，而软件 Bluetooth 输出没有真正进入播放路径。即使接通软件路径，仍存在软件 HAL 的帧提交边界问题。

## 根因与修复思路

### 1. AudioPolicy 仍选择 primary 的 A2DP 输出

原 `audio_module_config_primary.xml` 包含三个蓝牙 A2DP 输出 `devicePort` 和对应三条 `route`。在全局关闭 A2DP 硬件卸载时，AudioPolicy 仍可能优先选择这条 QTI 硬件路径；连接外部设备失败后，软件 Bluetooth 输出没有及时接管。

修复候选只移除：

- `bt_a2dp_out`
- `bt_a2dp_headphones`
- `bt_a2dp_speaker`

以及指向它们的三条 route。XML 的其他字节保持不变，路由引用检查通过。这个改动的目的，是让 AudioPolicy 使用 Bluetooth 软件模块提供的 `BT A2DP Out`，并非关闭 LHDC 或改变耳机协商能力。

### 2. 软件 HAL 把一次 PCM 提交截短

从这台设备的实际 `audio_sw.so` 构造函数和 transfer 方法可以还原单次提交上限：

\[
N_{\mathrm{cap}}=\left\lfloor\frac{f_sT_{\mu s}}{10^6}\right\rfloor,
\qquad
N_{\mathrm{send}}=\min\left(N_{\mathrm{cap}},N_{\mathrm{request}}\right).
\]

其中 \(f_s\) 为采样率，\(T_{\mu s}\) 为编码周期（微秒），\(N_{\mathrm{request}}\) 为调用者请求的帧数。

实测边界如下：

| 编码 | 采样率 | 编码周期 | 单次上限 | 调用者请求 | 每帧字节 |
|---|---:|---:|---:|---:|---:|
| AAC | 48 kHz | 实测边界 | 1014 帧 | 1024 帧 | 4 |
| LHDC V5 | 48 kHz | 20 ms | 960 帧 | 1024 帧 | 6 |

AAC 原路径第一次只提交：

\[
1014\times4=4056\ \text{字节},
\]

而完整请求是 \(1024\times4=4096\) 字节。剩余 10 帧再次提交时，输入头部已经变为零；原有 1024 帧请求的尾部实际有正常测试音，因此不能把异常解释成测试音本身的静音。修正后，同一队列收到完整的 4096 字节，用户确认电流声消失。

LHDC 的实测上限为：

\[
\left\lfloor\frac{48000\times20000}{10^6}\right\rfloor=960\ \text{帧},
\]

同样小于 1024 帧请求。其元数据为 48 kHz、24 bit、20 ms 周期、每帧 6 字节。

修复补丁只在以下条件成立时，允许 A2DP 输出按调用者请求提交完整帧数：

\[
\text{mIsInput}=\text{false}
\;\land\;
\text{proxy}\ne\text{null}
\;\land\;
\text{unsigned}(\text{sessionType}-1)<2.
\]

条件取自该库中实际 `BluetoothAudioPortAidl::isA2dp` 的判断。输入、HFP、LE、助听器和未知 session 保留原有限帧逻辑；乘法溢出检查、FMQ 容量分段写入、实际返回字节数和 CFI 检查保留。静态检查覆盖 4096 组控制流路径，ELF 大小、头和表不变。

## 修改范围

模块只覆盖两个经过原文件哈希核对的系统文件：

| 文件 | 原始 SHA-256 | 修复后 SHA-256 |
|---|---|---|
| `/vendor/etc/audio/audio_module_config_primary.xml` | `041df9a367eb3afb03ddfa0b7ecf0ea291fc7f419f8af691f5daea6ae5da75de` | `aae196a83b5f7455bd59d7e66da96f43ae6bc03ff5f8cc15ad8a2abc2b4616b1` |
| `/vendor/lib64/hw/android.hardware.bluetooth.audio_sw.so` | `a7ed67d6c1b9bab53cf09b3908e508dad52cb91a2349d217df4880a80ce3d916` | `8a9af521e26500b24e5b715a1667086565ca91d86507aec0ee4d07729eb54395` |

安装方式为 KernelSU 模块：

- 使用模块自己维护的 bind mount 覆盖上述文件，不写系统分区；
- 修改版本、载荷哈希或覆盖来源时会拒绝启用；
- 不修改已有的 `c17fix_audio` 模块；
- 运行时通过 KernelSU 的 `resetprop -n` 开启 LHDC 和关闭 A2DP 硬件卸载；
- 持久属性保持原来的 `persist.bluetooth.a2dp.lhdc=false` 和 `persist.bluetooth.a2dp_offload.disabled=false`，因此禁用模块并重启可以回到 AAC 基线。

## 当前验证状态

听感结论均来自用户实机确认；日志、编码协商和路由状态只用于核对路径，不能替代听感。

已经确认：

- AAC 原硬件卸载路径正常；
- 软件 AAC 修正完整帧后，测试音和正常音效均干净；
- 软件 LHDC V5、48 kHz / 24 bit，测试音干净；
- 修正后的真实播放器内容可通过 LHDC V5 播放正常；
- 一键 Action 可解除挂载、恢复原文件和 AAC，5 秒测试音完整路由 A2DP；
- 某次整机重启后，系统能自动启用挂载、协商 LHDC V5 48 kHz / 24 bit，并实际使用软件 `BT A2DP Out`；随后播放器的声音也经用户确认正常。

尚未收尾：

- 在一次“开机或重新启用后立即播放”的流程中，耳机约第 5 秒完成连接，而旧脚本在蓝牙开启后固定等待 3 秒。AudioPolicy 输出接入失败后的重试被漏掉，播放器可能选中扬声器。单次蓝牙重新连接可以恢复，实际协商仍是 LHDC V5 48 kHz / 24 bit，声音正常。模块正在改为依据 A2DP 输出是否可用进行等待和重试，之后仍需完成整机重启、即时回退、重新启用和最终播放器听感的回归验证。
- 96 kHz / 192 kHz 尚未验收；
- 已对一次成功的 LHDC V5 软件编码做进程级 CPU 采样，见[资源开销说明](measurements/2026-11-16-lhdc-cpu/README.md)；它尚未与 AAC 同条件对照，也未做功率测量；
- 最终版 ZIP、源码和验证记录尚未提交到本仓库。

## 安装与回退

最终版验证完成后，将在 KernelSU 管理器中安装 ZIP 并重启。安装包会核对这些文件的原始版本；不同 ROM 或不同系统库版本不应直接使用。

即时回退：

1. 在 KernelSU 打开 **Y900 ColorOS LHDC audio repair**；
2. 点模块的“操作 / Action”；
3. Action 会禁用模块、解除自己拥有的挂载，恢复原文件并重连音频，使设备回到 AAC 基线。

也可以在 KernelSU 关闭模块后重启。重新启用则在 KernelSU 打开模块并重启。

## 已知限制

- ELF 跳板位于原有对齐填充区，没有独立的 unwind FDE。异步采样时，恰好在此 48 字节区间内的栈回溯可能不完整；
- FMQ 背压仍可能产生短写或等待原有有限超时；
- 修复只针对该 Y900 ColorOS 17 版本和上述原文件哈希，不能推广到其他机型或 ROM；
- 仓库中的厂商二进制和配置修改仅用于私人设备修复，再分发许可尚未确认。
