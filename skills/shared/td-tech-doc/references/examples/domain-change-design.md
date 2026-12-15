# 一、背景

**馆方**签发借展凭证时需指定到期时间，也可撤销仍有效的凭证。<br>
**借展方**可查询凭证当前是否有效。到期或撤销后仍能查到原记录。

**需求单**　https://example.org/exhibits/27

```mermaid
stateDiagram-v2
    state "有效（active）" as active
    state "已到期（expired）" as expired
    state "已撤销（revoked）" as revoked
    [*] --> active: 签发
    active --> expired: 凭证到期
    active --> revoked: 馆方撤销
```

**expired** 是查询时计算的状态。到期不触发交易，也不发撤销事件。

# 二、合约存储设计

## 2.1 存储键设计

```go
const (
    // 原有键。permit:{permitId} 保存借展凭证。
    loanPermitKey = "permit:%s"

    // 新增索引。active:{exhibitId} 保存当前凭证编号 permitId，凭证可能已到期。撤销时删除。
    activeLoanKey = "active:%s"
)
```

同一展品最多有一份有效凭证。签发前按索引读取凭证，仍有效则拒绝签发，已到期则允许新凭证替换索引。撤销成功时删除索引，保留凭证。

**旧凭证**　同一展品有多份有效凭证时，先由馆方处理冲突。仅为仍有效的旧凭证补建索引，完成后再开放签发。

## 2.2 凭证数据结构

```go
type LoanPermit struct {
    PermitID  string `json:"permitId"`
    ExhibitID string `json:"exhibitId"`
    Borrower  string `json:"borrower"`
    ExpiresAt *int64 `json:"expiresAt,omitempty"` // 新增，到期时间，旧凭证可缺省
    Status    string `json:"status"`
}
```

| **类型、字段** | **变更类型** | **变更内容** |
| :--- | :--- | :--- |
| **LoanPermit.ExpiresAt** | 新增 | **新凭证**　必填 Unix 秒，须晚于签发时的账本时间，传 0 拒绝签发<br>**旧凭证**　缺少该字段时不设到期时间 |
| **LoanPermit.Status** | 取值扩展 | **存储**　新增 **revoked**（已撤销）<br>**查询**　仅当状态为 **active** 且账本时间已达到到期时间时，返回 **expired** |

# 三、合约方法设计

## 3.1 合约方法定义

```go
// 原有方法，签发新增 expiresAt，查询返回的 LoanPermit 新增 ExpiresAt。
IssueLoanPermit(permitID, exhibitID, borrower string, expiresAt int64) error
GetLoanPermit(permitID string) (LoanPermit, error)

// 新增方法
RevokeLoanPermit(permitID string) error
```

## 3.2 合约事件定义

<!-- 只选与实际载荷相符的写法。直接新增字段时按下例写行尾注释。
若旧事件只通过内嵌对象带出新字段，在事件定义上方写清路径和来源，例如
// 原有事件，外层不变。Permit.ExpiresAt（permit.expiresAt）取签发成功时实际保存的到期时间。
不要给外层另加字段，也不要把这条编写提示写进成稿。 -->

```go
// 原有签发事件。签发成功后发出。
type LoanPermitIssued struct {
    PermitID  string `json:"permitId"`
    ExhibitID string `json:"exhibitId"`
    Borrower  string `json:"borrower"`
    ExpiresAt int64  `json:"expiresAt"` // 新增，取本次写入的 LoanPermit.ExpiresAt 值
}

// 新增撤销事件。仅在馆方撤销成功后发出。
type LoanPermitRevoked struct {
    PermitID  string `json:"permitId"`
    ExhibitID string `json:"exhibitId"`
}
```

## 3.3 变更说明

| **合约方法** | **变更类型** | **变更说明** | **事件** |
| :--- | :--- | :--- | :--- |
| **IssueLoanPermit** | 请求字段新增 + 业务规则调整 | 新增 **expiresAt**。凭证编号已使用、展品已有有效凭证或到期时间无效时拒绝签发<br>同一交易保存凭证并更新展品索引 | **LoanPermitIssued** 新增 **ExpiresAt** |
| **GetLoanPermit** | 响应字段新增 + 业务规则调整 | 返回 **LoanPermit.ExpiresAt** 和当前状态<br>查询不改写凭证和索引 | - |
| **RevokeLoanPermit** | 新增 | 按链上身份校验馆方签发权限。仅允许撤销仍有效的凭证<br>同一交易将状态改为 **revoked** 并删除展品索引 | **LoanPermitRevoked**，携带凭证编号和展品编号 |
