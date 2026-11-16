# LHDC V5 软件编码的进程级 CPU 采样

这是 2026-11-16 对 Y900（TB522FU / `SM8750P`，8 个逻辑 CPU）的一次有界测量。测试时模块已启用、硬件卸载关闭，耳机 OPPO Enco X3 实际协商为 **LHDC V5、48 kHz、24 bit、stereo、20 ms 周期**。没有进行 AAC 对照，也没有测功率或电池电流。

## 结论

在 35 秒测试音持续播放期间，以下三个进程的 CPU 时间合计均值为：

| 进程 | 占一个 CPU 核 |
|---|---:|
| `audioserver` | 1.71% |
| `audiohalservice.qti` | 2.47% |
| `com.android.bluetooth` | 10.72% |
| **合计** | **14.90%** |

换算为八核整机容量：

\[
u_{\mathrm{SoC}}=\frac{14.90\%}{8}\approx1.86\%.
\]

这相当于约 \(0.149\) 个核心等效算力。同一个进程组合在前 6 秒未播放阶段均值是 11.50%，差值为 3.40 个百分点，即约 0.034 核。这个差值只表示“本次播放窗口减去前后短暂静置窗口”，没有做 AAC 对照，也没有隔离后台任务，不能直接当作 LHDC 相对 AAC 的增量。

采样中位数为 20.00% 单核、最大 25.00%、最小 0.0%。播放期间前段编码较密、末段蓝牙负载下降，故均值低于中位数。每个时间点含三个进程共用一个 `/proc/stat` 帧，每行原始值保留在 `process_cpu.tsv`。

## 逻辑吞吐

每个 20 ms 编码周期：

\[
N=f_sT=48000\times0.020=960\ \text{帧},
\]

立体声 24 bit 每帧 6 字节：

\[
B=960\times6=5760\ \text{字节/周期}.
\]

因此 PCM 输入速率：

\[
R=48000\times2\times24=2{,}304{,}000\ \text{bit/s}.
\]

同次 LHDC V5 日志报告的输出码率是 \(403\sim411\ \mathrm{kbps}\)，压缩比约：

\[
\frac{2304}{403\sim411}\approx5.6\sim5.7.
\]

测试音的实际 HAL 请求为 1024 帧，即每 20 ms 左右一次提交；完整测试写入 1,680,000 帧，零次部分写、零次写错误，实际路由始终为 `TYPE_BLUETOOTH_A2DP`。音频探针的应用输入是 16 bit，而蓝牙协商是 24 bit；两者是不同层级的格式，CPU 采样以实际蓝牙数据流为准。

## 方法与限制

`sample.sh` 同时启动测试音并每秒读取：

- `date +%s`：墙钟秒；
- `/proc/stat` 的 CPU 累计时间；
- 三个进程 `/proc/<pid>/stat` 的 `utime+stime`。

Linux `proc` 的进程级 `utime+stime` 已聚合该进程所有线程。100 Hz 的时钟滴答下，每秒 1 tick 是 1% 单核：

\[
u_{\text{single-core}}=100\frac{\Delta(\text{utime}+\text{stime})}{\text{CLK\_TCK}\,\Delta t}.
\]

分析脚本排除跨 PID 重启、负增量及超过 2 秒的采样间隔；没有补齐缺失数据。来源为 [Linux proc(5)](https://man7.org/linux/man-pages/man5/proc.5.html)。Git 中只是公开的采集脚本与原始样本，不是常驻服务。

复算：

```sh
python3 measurements/2026-11-16-lhdc-cpu/analyze.py
```

当前数据的时间是设备 Unix 秒 `1794832689` 至 `1794832737`，约 `20:38:09` 至 `20:38:57`（Asia/Shanghai，设备时钟）。测试音本身为 35 秒；采样窗口包含前后静置，因此总时长是 48 秒。`result.json` 由同一份 `process_cpu.tsv` 和 `analyze.py` 生成。

## 能说明与不能说明

能说明：这次成功播放的 LHDC V5 软件编码路径，三个相关进程合计约 0.15 核；蓝牙进程占了其中大多数。完整 PCM 提交期间，采样没有显示持续的高 CPU 尖峰。

不能说明：耳机端的解码开销、AAC 编码的真实 CPU、整机瓦数、电池续航变化或 96/192 kHz 负载。若仅按采样率和帧数线性外推，96 kHz 和 192 kHz 会分别约到 0.30 核和 0.60 核，但这需要实测，滤波器、码率自适应和内存带宽都可能改变结果。软件编码增加的是平板的编码工作；耳机仍然负责解码。

原始文件：

- `process_cpu.tsv` — 逐秒 3 进程 CPU 计时与整机 CPU 累计值；
- `audio_probe.txt` — 同一测试音的路由、写入和结束记录；
- `sample.sh` — 设备端采样脚本；
- `analyze.py` — 复算脚本；
- `result.json` — 对上述样本的汇总输出。
