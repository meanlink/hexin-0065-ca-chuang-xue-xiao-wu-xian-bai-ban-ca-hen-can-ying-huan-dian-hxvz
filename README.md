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

## 纹理口径

以固定光型的 8×8 图块计算平均暗度、行差和列差的平均绝对值、最大连续行列暗度占比和像素波动。在三类共 30 份带变化的合成图块训练 80 棵随机森林，固定随机种子 441，最高概率低于 0.60 标记 uncertain。横向条状残影才触发换垫，交付依据绑定新版的 clear 复扫。
