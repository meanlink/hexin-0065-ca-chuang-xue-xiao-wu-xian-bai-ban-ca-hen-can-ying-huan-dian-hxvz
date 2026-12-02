# 擦窗 · 学校无线白板擦痕残影换垫

青滩教具值班室有四名值班员。教室周转一批模拟无线白板擦，教具回库前通过固定扫光看板面。以前室内光与固定扫光混用，擦痕也常与点污混写，换过擦垫之后还可能沿用旧扫描。本后端用 8×8 合成亮度阵列判断残影，保存擦垫变更及独立复扫。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18494/health
curl -fsS http://127.0.0.1:18494/openapi.json
```

网关、后端、PostgreSQL 为 18494、19494、17994，Redis 保存 Worker 心跳。环境文件设置口令、JWT、端口、seed。固定扫光和存档业务位于 backend/domain，数据关系见 backend/migrations。重复 seed 保留换垫记录。宿主开发配置 DATABASE_URL、REDIS_URL、JWT_SECRET、PROJECT_ID，运行 uvicorn main:app 和 python -m core.queue_worker。许可见 LICENSE。

| 账号 | 演示密码 | 职责 |
|---|---|---|
| admin | admin-hexin-demo | 复扫见证签发、查审计 |
| operator | operator-hexin-demo | 录像素、报残影、换垫和复扫 |
| viewer | viewer-hexin-demo | 查扫光标识、纹理和复扫单 |

从 POST /auth/login 获取 Bearer 凭证。角色见 core/access.py，扫描模式与纹理类见 domain/scans.py、domain/training.py、domain/forest.py 及迁移 020，换垫与复验见 domain/swaps.py 和迁移 030。

## 周转剧本

1. 10:00 用 GET /heads/HEAD-X02 查询擦头当前 PAD-STOCK02 及 LIGHT-GRAZE 固定扫光。
2. 10:15 向 POST /heads/HEAD-X02/scans 提交 ref、light_profile、grid。八行八列写合成亮度，光型不符就退回。
3. 10:17 POST /scans/{ref}/classify 启动随机森林，GET /jobs/{id} 回报 horizontal，同时保留纵向梯度与连续暗行占比。clear 扫描不能据此换垫。
4. 10:25 POST /heads/HEAD-X02/pad-swaps 填 ref、scan_ref、label。换成第二版后用 POST /swaps/{ref}/rescans 固定读取；第一轮有横条，无法签批。
5. 10:40 第二轮复扫得到 clear，原版清晰截图依然不能代替新版。
6. 10:45 班长用 POST /swaps/{ref}/sign 提交新的 scan_ref。GET /swaps/{ref} 保留前后复扫的状态。

## 转向配对（旧划痕不得触发换垫）

板面上的旧划痕在单图判定下也会被写成 horizontal。换垫前必须用**同一板面**（同一 HEAD 与 BAY）、**同一固定扫光**（`LIGHT-GRAZE`）、**同一擦垫版本**，给同一擦垫各录一张原向图（`orientation=original`）和擦垫转 90° 后的图（`orientation=turned`），两张都是 8×8 亮度阵列。

1. `POST /heads/HEAD-X02/scan-pairs` 提交 `{ref, original:{ref,light_profile,grid}, turned:{...}}` 建立配对（也可用 `original_scan_ref`/`turned_scan_ref` 引用已通过 `/heads/{code}/scans` 录入并带 `orientation` 的两张图，或传 `images:[原向,转向]`）。光型与 bay 固定光不符即退回；两图必须属于该头当前擦垫版本。
2. `POST /scan-pairs/{ref}/classify` 入队 `classify_scan_pair`（202 + job），worker 用**同一次训练**（同一 30 份库、80 棵树、种子 441 的一次 fit）判两张图；除原有 `pattern/posterior` 外，按行/列暗度与梯度给出 `direction`（`horizontal`/`vertical`/`none`），两图共享 `training_run`。同步直判可用 `POST /scan-pairs/{ref}/judge`。
   - `eligible`：原向纹向为 horizontal、转 90° 图为 vertical——横纹跟着擦垫转向，才准换垫；
   - `ineligible`：两图纹向相同（划痕固定在板上、不随擦垫转，即旧划痕）或转向关系不符，换垫 409；
   - `uncertain`：方向性特征不足，按判纹失败处理，可用原配对重试。
3. `POST /heads/HEAD-X02/pad-swaps` 在原 `scan_ref` 之外新增 `pair_ref`（两者二选一；旧单图流程保持不变）。配对已 `eligible` 时立即领新垫并建 `state=issued` 换垫单；配对尚无新判（含补拍之后）时换垫单先入账为 `state=awaiting_judgment` 并返回 202，**此时不领垫**；`ineligible` 直接 409 且不留单。
4. 补拍 `POST /scan-pairs/{ref}/supplement` 只提交一张新图与 `slot`（或 `orientation`，取 `original`/`turned`）：配对版本号 +1、只换指定一张，旧判定即刻作废、旧配对组合存入 `scan_pair_versions` 仍可追溯。
5. 补拍与换垫并发时按头部行锁串行、以入账顺序裁决：补拍先提交则换垫单绑定新配对版本并等待新判；领垫（换垫单 issued）先提交则补拍 409 退回、新图不落库。
6. `POST /swaps/{ref}/retry`（别名 `/swaps/{ref}/resubmit`，或用同一换垫单 `ref` 再 POST 一次 `/heads/{code}/pad-swaps`）用该单**绑定的原配对版本**重新做同次训练判纹：合格后只发放一次新擦垫（重复重试幂等，不重复领垫）；仍判纹失败置 `judgment_failed` 可继续重试；判定不通过置 `rejected` 并返回 409。
7. `GET /swaps/{ref}` 的 `pair` 字段可核对该单绑定的两张图（ref、grid、模式）与各自 `pattern/direction/posterior`；`GET /scan-pairs/{ref}` 另含版本历史与关联换垫单。换垫后的 `POST /swaps/{ref}/rescans` 固定读取与 `POST /swaps/{ref}/sign` 复扫签批流程照旧。

资源路径同时提供兼容别名：`/heads/{code}/pairs`、`/heads/{code}/pad-pairs`、`/scan-pairs`（体带 `head_code`）、`/pairs/{ref}`、`/pad-pairs/{ref}`、`/orientation-pairs/{ref}`，以及补拍动作别名 `/reshoot`、`/retake`、`/recapture`、`/replace`。

## 纹理口径

以固定光型的 8×8 图块计算平均暗度、行差和列差的平均绝对值、最大连续行列暗度占比和像素波动。在三类共 30 份带变化的合成图块训练 80 棵随机森林，固定随机种子 441，最高概率低于 0.60 标记 uncertain。横向条状残影才触发换垫，交付依据绑定新版的 clear 复扫。转向配对在同一模型一次 fit 上同时判两张图，并由连续暗行/暗列占比与行/列梯度导出纹向 `horizontal`/`vertical`/`none`：只有原向横纹随擦垫转 90° 变为纵向才放行换垫，板面旧划痕两图同向会被拒绝。
