# 一、背景

**窑工**开窑时可指定保温时长或沿用默认值，烧制中可调整升温速度。<br>
**质检员**可在烧制记录中查看实际采用的时长。

**需求单**　https://example.org/ceramics/42

# 二、库表变更

```mermaid
erDiagram
    kiln ||--o{ firing : "kiln.id 对应 firing.kiln_id"
    kiln {
        bigint id "窑炉编号"
        int default_minutes "默认保温分钟数"
    }
    firing {
        bigint id "烧制编号"
        bigint kiln_id "窑炉编号"
        int hold_minutes "新增 · 实际保温分钟数"
    }
```

| **表** | **变更类型** | **变更内容** |
| :--- | :--- | :--- |
| **firing** | 修改 | 新增 **hold_minutes**，保存开窑时确定的保温时长。旧记录为空 |

# 三、合约方法设计

## 3.1 合约方法与事件定义

```go
// 原有方法
StartFiring(plan FiringPlan) error
SetHeatRamp(kilnID string, ramp string) error

type FiringPlan struct {
    KilnID      string `json:"kilnId"`
    HoldMinutes int    `json:"holdMinutes"` // 新增，单位为分钟
}

// 原有事件。Plan 新增 HoldMinutes，取合约写入的值。
type FiringStarted struct {
    Plan FiringPlan `json:"plan"`
}
```

## 3.2 变更说明

| **合约方法** | **变更类型** | **变更说明** | **事件** |
| :--- | :--- | :--- | :--- |
| **StartFiring** | 请求字段新增 + 业务规则调整 | **FiringPlan** 新增 **HoldMinutes**，只允许 10 至 90 分钟 | **FiringStarted**，实际时长见 **Plan.HoldMinutes** |
| **SetHeatRamp** | 请求字段新增 + 业务规则调整 | 新增 **ramp**。窑温超过 600 ℃ 时拒绝切换到快速升温 | - |

# 四、接口变更

**完整接口文档**　https://example.org/ceramics/api

## 4.1 前后端接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **StartFiring** | 请求字段新增 + 业务规则调整 | 新增 **holdMinutes**，可选，单位为分钟 | - | **未传**　服务取该窑炉的默认值<br>**提交前**　服务检查时长，超出 10 至 90 分钟则拒绝 |
| **SetHeatRamp** | 请求字段新增 | 新增 **ramp**，取 **slow** 或 **fast** | - | 服务原样转交。窑温超过 600 ℃ 时，合约拒绝 **fast**，保持原升温速度 |

## 4.2 内部接口变更说明

| **接口** | **变更类型** | **请求变更** | **响应变更** | **备注** |
| :--- | :--- | :--- | :--- | :--- |
| **ListFirings** | 响应字段新增 | - | 每条记录新增 **holdMinutes**，旧记录返回空值 | 质检端将空值显示为“未记录” |

# 五、核心流程变化

## 5.1 开窑

```mermaid
sequenceDiagram
    autonumber
    actor U as 窑工
    participant S as 烧制服务
    participant C as 烧制合约
    participant D as 业务库
    U->>S: StartFiring
    opt 未指定保温时长
        S->>D: 按窑炉编号查询默认时长
        D-->>S: kiln.default_minutes
    end
    alt 时长小于 10 或大于 90 分钟
        S-->>U: 拒绝开窑
    else 时长在允许范围内
        S->>C: StartFiring(plan)
        C->>C: 复核 HoldMinutes 是否在 10 至 90 分钟内
        alt 复核失败
            C-->>S: 拒绝开窑，不发事件
            S-->>U: 开窑失败
        else 复核通过
            C->>C: 保存烧制方案
            par 操作结果
                C-->>S: 开窑成功
                S-->>U: 开窑成功
            and 记录同步
                C-->>S: FiringStarted
                S->>D: 将 Plan.HoldMinutes 写入 firing.hold_minutes
            end
        end
    end
```

## 5.2 调整升温速度

```mermaid
sequenceDiagram
    autonumber
    actor U as 窑工
    participant S as 烧制服务
    participant C as 烧制合约
    U->>S: SetHeatRamp
    S->>C: SetHeatRamp(kilnID, ramp)
    alt 窑温超过 600 ℃ 且选择 fast
        C-->>S: 拒绝切换
        S-->>U: 保持原升温速度
    else 允许切换
        C->>C: 保存升温速度
        C-->>S: 设置成功
        S-->>U: 设置成功
    end
```
