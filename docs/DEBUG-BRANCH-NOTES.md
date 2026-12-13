# woe-debug-logging 分支说明

> **⚠️ 本文档描述的 TCP 修复(`patches/0010-zte-np-wan-port-debug-stat.patch`)只在 `woe-debug-logging` 分支,没有合入 `main`。**
> `main` 目前是否带有旧的"仅 port 6"版本见文末「main 的现状」。

## 三个问题与结论

| # | 现象 | 根因 | 修复 | 所在分支 |
|---|------|------|------|----------|
| 1 | CPU 发出的组播/广播(ARP 等)被 NPU 静默丢弃,Mac↔手机 ping 不通 | TX 描述符 `metadata[4]` bit 26 (`0x04000000`) 必须在目的 MAC 为组播/广播时置位 | `zx279133-netdev.c` 对非 PON 组播帧 `|= BIT(26)` | main + debug |
| 2 | 开 WOE 后 Mac ping 手机 → 内核 oops (`__ieee80211_subif_start_xmit+0x60`) | WOE 出口走 `dev_queue_xmit` 必崩;直接调 `ndo_start_xmit` 稳定(对照实验已证实) | `zx279133_wifi_idm_egress_xmit` 改为直接 `ndo_start_xmit`(debug 分支为 `zwrt_wifi_direct_xmit=1` 默认) | main + debug |
| 3 | 经路由转发的 TCP(WAN→LAN)握手后卡死,"上不了网" | 处于 WAN 角色的入口端口,SPA attr 0x47(word 19)的 **bit 15 (debug_stat enable)** 必须置位 | `0010-zte-np-wan-port-debug-stat.patch`(内层 743):`zx279133_direct_port_mode_write()` 对 WAN 角色写 `0x148e8000`,port 6 初始化同样 | **仅 debug** |

## 问题 3 详情

- 现象:SYN / SYN-ACK / FIN 能过,WAN→LAN 的数据段永远出不了 NPU(Mac 抓包只见 SYN-ACK 和 FIN,SACK {158:159})。ICMP/UDP 正常。软件、硬件 flow offload 都复现(不是 flow offload 的锅)。
- 运行时二分(`zwrt_poke`):
  - WAN 在 lan1(hw port 6):`148e0000` 失败,`148e8000` 正常;只改 ERAM 镜像 → 失败;只改 mem 12 → 失败。
  - WAN 换到 lan2(hw port 2):`148e0000` 失败,`148e8000` 正常,改回 `148e0000` 又失败。
  - 结论:**任何** WAN 角色端口都需要 bit 15,不只是 port 6。
- bit 15 = OEM `mf_port_debug_stat_set()` 的 per-port debug_stat 使能。
- 验证命令(路由器上):
  ```sh
  echo "g 2 13" > /sys/module/npu/parameters/zwrt_poke        # 读 mem 2 word 19 (十六进制参数)
  echo "s 2 13 148e8000" > /sys/module/npu/parameters/zwrt_poke  # 运行时写入
  curl --interface en9 http://223.5.5.5/                       # Mac 上经路由转发测试
  ```
- LAN 角色是否需要该 bit:未验证(目前 LAN 保持 `0x148c0000`,实测正常)。

## 如何并入 main

把 `patches/0010-zte-np-wan-port-debug-stat.patch` 复制为 `main` 上的下一个编号(`0006-...`),内层 743 编号需排在所有改 `zx279133-np.c` 的补丁之后。需要你明确要求后再做。

## main 的现状

误操作:`main` 上提交了 `3729819`,新增 `patches/0006-zte-np-port6-debug-stat.patch`(**仅 port 6** 的旧版,对 WAN 在 lan2/3/4 无效)。已向你说明,待你决定是 revert 还是保留。
