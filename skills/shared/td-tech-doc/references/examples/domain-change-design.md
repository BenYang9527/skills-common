# 一、背景

展品借展凭证新增有效期限和撤销操作。展品在同一时刻最多有一份有效借展凭证。凭证到期后查询仍可取得原记录。

```mermaid
stateDiagram-v2
    [*] --> active: 签发
    active --> expired: 账本时间到期
    active --> revoked: 撤销
```

**expired** 由账本时间计算。查询到期凭证时不会写回状态。

# 二、合约存储设计

## 2.1 存储键设计

```go
const (
    // permit:{permitId} → LoanPermit，保存凭证主体。
    loanPermitKey = "permit:%s"

    // active:{exhibitId} → permitId，定位展品的当前凭证。
    activeLoanKey = "active:%s"
)
```

签发前按索引读取凭证，仍有效则拒绝重复签发。签发成功后索引指向新凭证，撤销时删除索引。

升级时，先用旧记录中仍有效的凭证补齐 **active** 索引，再开放新版签发。同一展品存在多张有效旧凭证时，先处理冲突。

## 2.2 凭证数据结构

```go
type LoanPermit struct {
    PermitID  string
    ExhibitID string
    Borrower  string
    ExpiresAt int64
    Status    string
}
```

| **类型、字段** | **变更类型** | **变更内容** |
| :--- | :--- | :--- |
| **LoanPermit.ExpiresAt** | 新增 | + **新凭证** 使用 Unix 秒，签发时须晚于账本时间。<br>+ **旧凭证** 缺少该字段时，继续长期有效。 |
| **LoanPermit.Status** | 取值扩展 | + **存储状态** 新增 **revoked**。<br>+ **查询状态** 已到期的 **active** 返回 **expired**，不写回。 |

# 三、合约方法设计

## 3.1 合约方法定义

```go
IssueLoanPermit(permitID, exhibitID, borrower string, expiresAt int64) error
RevokeLoanPermit(permitID string) error
GetLoanPermit(permitID string) (LoanPermit, error)
```

## 3.2 合约事件定义

```go
// 签发成功后记录签发事件。
type LoanPermitIssued struct {
    PermitID  string
    ExhibitID string
    Borrower  string
    ExpiresAt int64
}

// 撤销成功后记录撤销事件。
type LoanPermitRevoked struct {
    PermitID  string
    ExhibitID string
}
```

## 3.3 变更说明

| **合约方法** | **变更类型** | **变更说明** | **事件** |
| :--- | :--- | :--- | :--- |
| **IssueLoanPermit** | 请求字段新增 + 业务规则调整 | + **入参** 新增 **expiresAt**。<br>+ **签发条件** 凭证 ID 未使用，展品无有效凭证。<br>+ **写入** 同一交易保存凭证与当前索引。 | **LoanPermitIssued** |
| **RevokeLoanPermit** | 新增 | + **权限** 按链上调用身份核对馆方签发角色。<br>+ **撤销范围** 仅限未到期的有效凭证。<br>+ **写入** 状态改为 **revoked**，同时删除当前索引。 | **LoanPermitRevoked** |
| **GetLoanPermit** | 响应字段新增 + 业务规则调整 | + **出参** 新增 **expiresAt**。<br>+ **状态计算** 以查询时的账本时间判定是否到期。 | — |
