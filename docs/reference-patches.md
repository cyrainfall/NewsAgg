# `reference/` 本机补丁清单

`reference/` **不入库**（ADR-0012）。它里面的 vendored 依赖被改过几处补丁，而这些补丁
**丢了不会报错**——只会表现成「某个源每天都在同一时刻失败」「发布点不动某个复选框」
这类难查的症状。2026-10-30 那次（[ADR-0085](adr/0085-github-source-timeout-and-prescreen-field.md)）
和 2026-11-14 那次都是同一族问题：**观测失真比故障本身贵**。

所以补丁清单写在入库的 `docs/` 里，重 clone / 换机器时照这份清单对一遍。

---

## 一、`reference/DailyHotApi`（热榜服务，ADR-0029）

### 1. `src/routes/github.ts` — github 源按请求走代理（**2026-11-14**）

```ts
// 第 1 次请求挂 dispatcher，之后退回直连兜底
let proxyAgent: ProxyAgent | undefined = new ProxyAgent(proxyUrl); // 默认 http://127.0.0.1:7897
const dispatcher = i === 0 ? proxyAgent : undefined;
const response = await fetch(url, { headers, signal, ...(dispatcher ? { dispatcher } : {}) });
```

**为什么**：直连 `github.com` 的 TLS 会**间歇**被掐（日志里是 `fetch failed` /
`terminated`，与 git push 同源），而 github 是七个源里唯一需要出口代理的。

**为什么不是进程级 `HTTPS_PROXY`**：2026-11-14 实测，给服务注入进程级代理（激活
`index.ts` 的 `setGlobalDispatcher`）后，**国内六个源全部**撞上 axios 的
`timeout of 6000ms exceeded`、全 500，只剩 github 通。全局 dispatcher 是全进程生效的，
不能用来解决单条路由的问题。**别再往 `ensure-hot.sh` 里加 `HTTPS_PROXY`**（脚本里已注明）。

**丢了会怎样**：github 源每天在采集时刻报 `HTTP Error 500: Internal Server Error`，
其它六个源正常——看起来像「github 挂了」，其实是补丁没了。

### 2. `src/index.ts` — 全局 ProxyAgent（**2026-10-27，保留但默认不激活**）

```ts
if (process.env.HTTPS_PROXY) { setGlobalDispatcher(new ProxyAgent(process.env.HTTPS_PROXY)); }
```

现在没人在启动时给它 `HTTPS_PROXY`，所以它是惰性的。**不要为了「修 github」去激活它**
（见上条）。留着是因为它是个开关：真要全流量走代理调试时手动带上即可。

### 3. 运行前提（不是补丁，但同理容易丢）

- `node_modules/` 不入库，需在目录里自行安装依赖，否则 `ensure-hot.sh` 报
  「找不到 node_modules/tsx」。
- `NODE_ENV=development` 是硬要求（不设服务根本不起），已由 `scripts/ensure-hot.sh` 钉住。

---

## 二、`reference/toutiao-ops`（发布链路，newsagg-publish）

### 4. `cli/src/browser.js` — 绕开系统代理（**2026-11-12**）

```js
// Clash 的系统代理会让 https://mp.toutiao.com 卡到 30s 超时，direct:// 1.2s 就到位。
// 注意 --no-proxy-server 在这个组合下不够（仍会走自动探测），必须显式 direct://。
'--proxy-server=direct://',
```

同一文件里还有一处：登录态以 cookie 文件为准（`NEWSAGG_COOKIE_FILE`），因为本机
Playwright 持久化上下文**不落盘**。

**丢了会怎样**：发布卡在 `page.goto: Timeout 30000ms exceeded`，看起来像登录失效。

### 5. `cli/src/publish-article.js` — `closeAnyDrawer()`（**2026-11-09**）

封面抽屉 `byte-drawer-wrapper` 偶发不关会拦截「作品声明」复选框的点击，导致长文连挂。
补丁在发布流程里显式收抽屉（`closeAnyDrawer` 定义处与调用处见文件的 `:352` / `:370`）。

**丢了会怎样**：长文发布偶发失败在「声明」那一步，重试也未必好。

---

## 自查（重 clone / 换机器后跑一遍）

```bash
# 1) 服务能起、github 走代理、其余六源直连
bash scripts/ensure-hot.sh
curl -s -o /dev/null -w 'github=%{http_code}\n' http://127.0.0.1:6688/github
grep -c "🔀 \[github\] 本轮优先走代理" reference/DailyHotApi/dailyhot.out.log   # 应 ≥1
# 只看**最近一次启动**之后的内容（历史日志里可能留着调试痕迹，整文件 grep 会误报 1）
last_block() {
  awk '/successfully runs on port/{n=NR} {a[NR]=$0} END{for(i=(n?n:1);i<=NR;i++)print a[i]}' \
    reference/DailyHotApi/dailyhot.out.log
}
last_block | grep -c "global dispatcher"   # 应为 0

# 2) 两个 vendored 补丁还在
grep -n "proxy-server=direct://" reference/toutiao-ops/cli/src/browser.js
grep -n "async function closeAnyDrawer" reference/toutiao-ops/cli/src/publish-article.js
```

## 相关

- [ADR-0029](adr/0029-collection-layer-findings-and-source-list.md) — 采集源清单与「本地部署是唯一可用实例」
- [ADR-0085](adr/0085-github-source-timeout-and-prescreen-field.md) — github 源超时的原始诊断（本文档的第 1、2 条是其后续）
- [ADR-0012](adr/0012-repo-layout-by-asset-and-phase-two-boundary.md) — `reference/` 为什么不入库
