# -*- coding: utf-8 -*-
"""Verify v2 filter with MACD exemption."""
old = {
    "001306": ("A", 86.4, 95.6, 3.486, 1.8, 4, 1.59),
    "603040": ("A", 82.0, 94.5, 3.307, 2.0, 7, 1.84),
    "002268": ("A", 99.9, 99.7, 2.643, 2.5, 6, 1.99),
    "001221": ("S", 94.3, 100.0, 1.813, 2.6, 1, 1.91),
    "603662": ("A", 75.2, 99.1, 1.596, 2.1, 3, -2.17),
    "003010": ("A", 95.2, 99.5, 1.524, 2.0, 1, 0.32),
    "603112": ("S", 98.4, 100.0, 1.466, 2.4, 3, 1.74),
    "002017": ("S", 83.0, 100.0, 1.301, 2.6, 4, -5.75),
    "002568": ("B", 99.8, 99.5, 0.966, 1.7, 1, -0.05),
    "600933": ("A", 99.8, 98.7, 0.722, 2.6, 1, -0.73),
    "000521": ("S", 89.4, 100.0, 0.462, 2.3, 7, -7.71),
    "603166": ("S", 77.9, 100.0, 0.447, 2.2, 4, -0.45),
}

print("=== v2 过滤验证（MACD>=2.5豁免）===")
print(f"{'代码':<8} {'旧评级':>4} {'RSI':>5} {'近高%':>6} {'MACD柱':>7} {'涨停':>4} {'今日涨跌':>8} {'处理':>8}")
print("-" * 72)

filtered_today = []
kept_today = []

for code, (old_rank, rsi, hip, macd, vr, lim, today) in sorted(old.items(), key=lambda x: -x[1][6]):
    reasons = []
    # v2 filter with MACD exemption
    if rsi > 95 and macd < 2.5:
        reasons.append("RSI>95")
    if hip >= 99.9 and rsi > 90 and macd < 1.5:
        reasons.append("高位派发")
    if lim >= 7 and macd < 2.5:
        reasons.append("涨停>=7")

    # v2 rank
    if macd >= 2.5:
        new_rank = "S"
    elif macd >= 2.0 and vr >= 2.0 and rsi < 90 and hip < 100:
        new_rank = "S"
    elif macd >= 2.0 or vr >= 2.0:
        if rsi > 90 and macd < 2.0:
            new_rank = "B"
        elif hip >= 100 and macd < 2.0:
            new_rank = "B"
        elif lim >= 5 and macd < 2.0:
            new_rank = "B"
        else:
            new_rank = "A"
    else:
        new_rank = "B"

    if vr > 2.5 and rsi > 90 and macd < 2.0:
        if new_rank == "S":
            new_rank = "A"
        elif new_rank == "A":
            new_rank = "B"

    if reasons:
        print(f"{code:<8} {old_rank:>4} {rsi:>5.1f} {hip:>5.1f}% {macd:>7.3f} {lim:>4} {today:>+7.2f}% {'FILTER':>8}  {' | '.join(reasons)}")
        filtered_today.append(today)
    else:
        print(f"{code:<8} {old_rank:>4} {rsi:>5.1f} {hip:>5.1f}% {macd:>7.3f} {lim:>4} {today:>+7.2f}% {new_rank:>8}  保留({old_rank}->{new_rank})")
        kept_today.append(today)

n_f = len(filtered_today)
n_k = len(kept_today)
avg_f = sum(filtered_today) / n_f if n_f else 0
avg_k = sum(kept_today) / n_k if n_k else 0

print("-" * 72)
print(f"过滤 {n_f} 只, 保留 {n_k} 只")
print(f"被过滤票平均涨跌: {avg_f:+.2f}%")
print(f"保留票平均涨跌:   {avg_k:+.2f}%")
print(f"优化效果: 保留比过滤好 {avg_k - avg_f:+.2f}%")
print(f"\nS级票: {[c for c,(r,rsi,hip,macd,vr,lim,t) in old.items() if macd>=2.5 or (macd>=2.0 and vr>=2.0 and rsi<90 and hip<100)]}")
