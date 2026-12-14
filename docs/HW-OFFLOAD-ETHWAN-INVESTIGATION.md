# 以太网 WAN 下的硬件流卸载(NPU 快速通道)调查记录

> 状态:**问题未解决**。本文件只在 `woe-debug-logging` 分支,没有进 `main`。
> 目前没有任何补丁能让硬件流在"以太网口当 WAN"时真正转发。`main` 上也没有相关"修复"。

## 1. 现象

- 板子:ZTE G7615 V1(ZX279132),`lan1`(2.5G,硬件口 6)当 WAN,做 NAT。
- `flow_offloading_hw=1` 时,每条 NAT 的 TCP 连接装上硬件流后卡死:
  LAN 客户端的 ACK 全部到不了服务器,服务器按指数退避重传 seq 1(Mac `tcpdump` 抓到)。
  下载死在服务器的初始窗口(阿里云约 51KB,清华约 15KB)。
- `flow_offloading_hw=0`(只用软件流卸载)正常。
- 就算"绕过"卡死,下行数据也全部经过 CPU(`lan1` 收包数 ≈ 数据量/1448),
  所以没有真正的硬件加速:CPU 高,跑不满千兆。

## 2. 已经排除的(运行时实测)

| 项目 | 做法 | 结果 |
|---|---|---|
| 队列选择 | 16 并发连接,队列各不同 | 都卡,与队列无关 |
| 内容/长度/时间戳 | 换下载范围、换服务器、ACK 带时间戳 | 都卡 |
| NAT 端口重写 | nft 强制 SNAT 改源端口 | 仍卡 |
| 流响应里的每一个位 | `zwrt_fx_up/dn` 逐位翻转 256 位 | 没有一位让流量留在硬件里 |
| 第 31 字节全部取值 | 1~127 | 低 2 位 =1 的能"下载完成",但上行命中计数不涨,见 §3 |

注意:曾经提交过一个"置位 `fast[31]` bit 0 修复"(`9903f07`),**是误判,已撤回**(`c32b80e`)。
它只是误开了原厂的 TCP 丢包规则(见 §3),让上行流不再命中、回落到 CPU 转发。

判定"真的走硬件"的标准(不要只看下载完成):
1. 下载完成;
2. `lan1` 的 `rx_packets/tx_packets` 增量远小于"数据量/1448";
3. `/sys/kernel/debug/zx279133-flows-19000000.ethernet` 里 `up stat0` / `down stat1` 的包计数随之增长。

## 3. 原厂 `np.ko` 离线分析结论

提取方法(原厂闪存 dump 在 `~/Downloads/g7615/闪存`):
`mtd12_rootfs1.bin`(JFFS2,用 venv 里的 `jefferson`)→ `kmoduletmp/kmodule.img`(squashfs,`unsquashfs`)→ `np.ko`、`switch.ko`
(aarch64,带符号;反汇编用 Apple `objdump --triple=aarch64`)。

1. **`fast_hashinfo_set`(0x6b514)** 构造 32 字节硬件流响应,缓冲区在 `x29+0x80`:
   - `byte0-1` 源端口,`byte14-15` 目的端口,`byte29` bit7 = SNAT,`byte30` bit0/1/2 = 目的 IP/源端口/目的端口重写 —— 和 ZWRT 一致。
   - **`byte31 = ((in[0] & 0x1f) << 2) | (in[0x18] & 3)`**。ZWRT 从不写这个字节(恒为 0)。
   - `in[0x18] == 1` 并且 `in[0xa8] == 0xff` 时 `fast_tcp_droprule_check` 返回真(原厂的 "TCP drop rule")。
     所以 `byte31` 低 2 位 =1 等价于启用该规则:流不再正常命中。这解释了 §2 的"假修复"。
   - 字节 20-21(出口端口)经 `fast_get_ppuport_from_sport` 表转换:sport 0–6 → PPU 口 1–7;15–48 → 15–48;57–60 → 49,50,51,53;其余非法。
     ZWRT 直接写 `hw_port`,对口 1–6 数值一致。
2. **以太网口当上联 = 原厂 `lan_up` / p2p 模式**:
   - `switch.ko:sw_set_p2pmode` → `zte_api_sw_lan_up_pon_set(1, 口号)`,设备由 `wan_name` 指定,口号 1..8。
   - `nppt_glb_lan_up_port_set(p)`:检查表 `{1,1,1,1,1,1,0}`,口 0–5 写 `0x100|p`,**口 6(原厂里的 PON)不带 `0x100`**;
     `nppt_glb_lan_up_en_set(1)` 置全局寄存器 `0x19000010` 的 bit 3。
   - `zte_api_fast_l3_session_add`(0xb20d0):方向 0(上行)且 `lan_up==1` 时,会话的端口字段被替换成 `lan_up_port`。
   - 会话方向来自 `FROM_WAN(dev)`;以太网设备 gemport 字段 =0xff,端口号放另一个字段(`switch.ko:sw_acl_hardfast_session_add`)。
3. ZWRT 的对应实现(`406-...direct-multiport-wan.patch`)对 `lan1`(硬件口 6)走**自己加的特例**:
   `hw_port == 6 && primary_hw_port == 6` → 写 `0x100 | (hw_port-1) | BIT(3)` = `0x10D`(口 5)。
   原厂没有这条路径,值很可能不对。**这是目前最可疑的差异,尚未实测。**
4. **`mf_port_iswanport_set(port, wan)`**:对该口 SPA word 71(0x47)读-改-写 bit 17(iswan)。ZWRT 一致(attr19 bit 17)。
   `mf_port_debug_stat_set` 对应 bit 15(已在 TCP 修复里用到)。
5. **二层**:原厂只有 `zte_api_l2_flow_debug_*`(调试接口)和 FDB(`mac_table_*`),**没有按流的二层硬件卸载**,
   二层靠 MAC 表硬件学习转发。因此"二层加速"没有对应的 L3 式流表可参考。
6. 原厂是 PON 光猫,WAN 默认是 PON;以太网 WAN 只在 `lan_up`/p2p 模式下存在。ZWRT 的硬件流写法主要照 PON 上行写。

尚未读完(离线):`wanid_get_wanid_by_mac` / `get_wanid`(上行流选哪个 WANID)、`fast_table_write`(表打包)、
`fast_hashinfo_set` 里三种出口端口编码分支(以及哪个条件选哪个)的完整含义。

## 4. 上机待做清单(需要路由器在线,不用编译)

前置:`192.168.1.1`,root 无密码;Mac 用 `curl --interface en9` 强制走有线网口。
运行时参数在 `/sys/module/npu/parameters/`(`zwrt_poke`)和 `/sys/module/fnoffload/parameters/`(`zwrt_fx_up` / `zwrt_fx_dn`)。
改完任何寄存器后,用**新连接**测试(硬件流是按连接建立的)。结束后重启即可恢复。

### 4.1 严格测试脚本(每个实验都用它)

```sh
# 路由器上记下 lan1 计数,Mac 上下载 1MB,再读计数
A=$(ssh root@192.168.1.1 'cat /sys/class/net/lan1/statistics/rx_packets /sys/class/net/lan1/statistics/tx_packets' | tr '\n' ' ')
curl -s --interface en9 --resolve mirrors.aliyun.com:80:223.100.33.80 -o /dev/null \
  -w "bytes=%{size_download} t=%{time_total}\n" http://mirrors.aliyun.com/ubuntu/ls-lR.gz -r 0-999999
B=$(ssh root@192.168.1.1 'cat /sys/class/net/lan1/statistics/rx_packets /sys/class/net/lan1/statistics/tx_packets' | tr '\n' ' ')
echo "$A -> $B"   # 判定:bytes=1000000 且 rx 增量远小于 ~700、tx 增量远小于 ~350 才算走硬件
```

### 4.2 实验

- [ ] **R1 读全局 lan_up 寄存器**:`echo "r 10" > /sys/module/npu/parameters/zwrt_poke; dmesg | tail`。
      记下值(预期 `0x10D` 附近:`0x100 | 5 | BIT3`)。
- [ ] **R2 改 lan_up 取值并测试**(先读原值保存,只改 `0x107|BIT3` 这些位):
      `0x10D`(现状,口 5)、`0x10E`(口 6 带 `0x100`)、`0x006|0x8`(原厂口 6 写法,不带 `0x100`)、`lan_up` 关闭(清 bit 3 与 `0x107`)。
      每种都跑 §4.1;用 `echo "w 10 <值>" > .../zwrt_poke` 写。**可能让 NPU 异常,先问用户。**
- [ ] **R3 上行流出口端口字段取值扫描**:当前 `fast[20]=6`(`hw_port`)。用 `zwrt_fx_up="14=<v^6>"`(十六进制)
      把它依次改成 1..7(PPU 口号),每次跑 §4.1。
- [ ] **R4 对照 SPA 属性**:`g <mem> 13` 读各口 word 19,确认 WAN 口(mem 6/12)有 bit 17(iswan)和 bit 15(debug_stat),
      LAN 口没有 bit 17。和原厂 `mf_port_iswanport_set` 的读-改-写语义核对。
- [ ] **R5 读硬件流条目本身**(参考 `zwrt_poke` 的 `e`/`R` 操作):把一条上行流在硬件里实际存的 32 字节读出来,
      与驱动想写的对比,看是写错还是硬件没按预期执行。布局未确认,可能做不成。
- [ ] **R6 下行流为什么命中却仍进 CPU**:对下行流扫端口/标志字段(`zwrt_fx_dn`),判据同 §4.1(`lan1` 收包数明显下降)。
- [ ] **R7 上行/下行命中计数**:每个实验后读 `up stat0` / `down stat1`:
      `grep -E " (up|down) " /sys/kernel/debug/zx279133-flows-19000000.ethernet`。

### 4.3 可能的结论与对应动作

| 实验结果 | 动作(需编译) |
|---|---|
| R2/R3 找到让流量留在硬件的取值 | 把 `lan_up` 写法/出口端口编码对齐成该取值,固化进驱动 |
| 都不行 | 在驱动里对"以太网 WAN 的 NAT 流"明确拒绝硬件卸载(PON 流不受影响),走软件卸载;并如实记录 |
| 以后接 PON | 再单独验证 PON 当 WAN 的硬件流(设计上是原厂跑过的路径,未实测) |

## 5. 相关修复(已确认有效)

- CPU 发出的组播/广播被 NPU 丢:TX 描述符 `metadata[4]` bit 26 必须置位(`main` 和 debug 分支都有)。
- 开 WOE 时 `__ieee80211_subif_start_xmit` oops:WOE 出口改为直接调用 `ndo_start_xmit`(`main` 和 debug 分支都有)。
- 经路由转发的 TCP 数据段丢失:WAN 角色端口的 SPA attr19 要置 bit 15(debug_stat)(`main` 和 debug 分支都有)。
  这和本文的硬件流问题**不是同一个**:它解决的是软件转发路径下的丢包。

## 5. (RETRACTED) "GLB reg 0x19000010 is not writable" was a tooling error

> **Retraction:** `zwrt_poke r/w` accesses the PPS block (`eth->pps_base`, 0x18000000), not NPPT (`eth->base`, 0x19000000). All readings/writes below hit PPS 0x18000010. lan_up (NPPT 0x19000010) has NOT been read or written yet. The conclusion "unsupported/unwritable" is unfounded. Patch 0012 adds `n`/`N` ops for the NPPT block; redo R1/R2 with them.

### (original, invalid) text

- OEM `nppt_base` is defined in `plat_132.ko` and is the DT `nppt` aperture (0x19000000), the same as ZWRT `eth->base`. OEM `lan_up` programming therefore targets the same register (idx 4 -> 0x10).
- Runtime test (`zwrt_poke "w 10 <v>"`, waiting >1 s between ops to respect the rate limit): written `0x10f`, `0x10e`, `0xe`, `0xa`, `0x8`, `0x0`, `0x3` all read back `0x2`. The register ignores these writes on this SoC (ZX279132) and in this state.
- So ZWRT's `lan_up` setup for hw_port 6 has no effect, and the experiments that varied it (R2) were all invalid.
- Open possibilities: (a) lan_up is unsupported on the ZX279132 variant (an ONT with PON uplink), so Ethernet-WAN HW NAT is not supported by this silicon; (b) a prerequisite (unlock/enable bit elsewhere) is missing.
- Not solved. Next: R3 (egress-port scan via `zwrt_fx_up="14=<v^6>"`), R4–R7; if none works, fall back to software offload for Ethernet-WAN NAT flows.

## 6. More OEM reading + tests (egress-port scan, byte31/byte27)

OEM `np.ko` re-read (corrects the earlier "droprule" reading):
- `zte_api_fast_l3_session_add` sets the session flag `in[0x18]=1` when session gemport (`+0x9c`) is `0xff` or `0xfe`, i.e. the flow egresses through an **Ethernet** device, and copies that gemport byte to `in[0xa8]`.
- `fast_hashinfo_set` copies `in[0x18]&3` into response byte 31 bits[1:0]. So **byte31 low2 = 1 is the OEM's normal marker for an Ethernet-egress upstream flow**, not a "TCP drop rule" by itself. If `in[0xa8]==0xfe && in[0x18]==1`, byte 27 bits[7:5] = 6 (0xC0).
- OEM Ethernet-uplink flows additionally need global `lan_up_en`/`lan_up_port` (reg 0x19000010), which cannot be written on this unit (section 5).

Tests (strict criteria: complete AND CPU not seeing every packet):
- Upstream `fast[20]` (egress port) = 1,2,3,4: still stalls, HW counters rise. 5,7: flow never hits. 6 (baseline) stalls. => egress port value is not the cause.
- `fast[31]=1` with `fast[27]` in {0x40,0x80,0xC0,0xE0}: downloads complete, but up HW counter does not rise.
- Per-interface counters for a 2.5 MB download with `fast[31]=1`: lan1 rx+1850, lan1 tx+1471, lan4 tx+1850 -> every data packet and most ACKs go through the CPU. Not hardware-accelerated.
- NOTE: lan1 rx_packets always counts inbound frames, so "lan1 rx ≈ bytes/1448" says nothing about offload; use lan1 tx (ACKs) and lan4 tx instead.

Hypothesis (unproven): Ethernet-egress flows only hit in HW when lan_up is enabled; the register ignores our writes, so the up flow is wrongly handled and ACKs are lost. Next options: find what gates writes to 0x19000010, or fall back to software offload for Ethernet-WAN NAT flows.
