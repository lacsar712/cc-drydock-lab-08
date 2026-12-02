# cc-drydock-lab · 坞检台

**领域**：其他垂类 · 其他（船舶坞修适航）  
**题号前缀**：`drydock-*`  
**端口**：12920  
**栈**：Starlette + Uvicorn + SQLite；多 HTML 真翻页 + 左侧钢蓝导航轨

## 主链（中文 UI）

船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证（草案/正式，正式签发作废草案）→ 扣留匣 → 出坞贯验

## 账号

| 用户名 | 密码 | 权限 |
|--------|------|------|
| dispatcher | drydock | 写库 |
| observer | drydock | 只读 |

## 启动

```powershell
cd claude-workspace/cc-drydock-lab
docker compose up -d --build
```

登录：http://127.0.0.1:12920/login

## 自检

```powershell
cd claude-workspace/scripts
python _baseline_thickness.py cc-drydock-lab
python _smoke_lab_access.py --dir ../cc-drydock-lab
```

## 外部设备占位

- `GET/POST /api/stubs/ultrasonic-gauge` → 501
- `GET/POST /api/stubs/dock-gate-plc` → 501

## drydock-08 · 同坞位互斥占坑闸

两路调度同坞位双申请禁止静默双成。正式占坑与争坞旁影分轨：

- **正式轨（进坞回执只跟这套）**：`berth_occupations` 活动锁键 `active_key` 部分唯一索引，
  同坞位同刻只准一席正式进坞；出坞/撤单释放锁键、历史保留可再占，锁键冻结拒回刷。
- **旁路轨（坞位灯读这套指纹）**：`berth_contention_ledger` 只追加，占坑败绩中文留痕，
  双绿影沉账册，绝不并入正式单占集合。
- 接口：`GET /api/berth-gate`（坞位灯总览）、`GET /api/berth-contention`（争坞账册）、
  `GET /api/work-orders/berth-gate?ship_id=`（工单侧按船闸读）；占坑被拒返回 409 中文回执。
- 测试：`tests/test_dd_f08_a.py`（dock_intake）、`test_dd_f08_b.py`（ship_registry）、
  `test_dd_f08_c.py`（repair_ticket）；并发复现脚本 `scripts/race_dd_berth_mutex_08.py`。
- 骨签：`drydock-08-同坞位互斥占坑闸`，尾签 `drydock-08`。

## 目录

- `backend/` Starlette 路由、services、seed、db
- `frontend/` 多页 HTML + `js/pages/*.js`
- `tests/` 主链与 seed 单测