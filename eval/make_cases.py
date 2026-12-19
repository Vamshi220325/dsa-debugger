# Regenerate the dataset: python eval/make_cases.py eval/cases
"""Writes eval/cases/*.json. Each case: buggy (or correct) submission plus a
ground-truth reference and generator, used ONLY by the evaluator."""
import json, sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
CASES = []

def case(id, title, expected, category, statement, samples, language, code, reference, generator, max_n=10, time_limit_s=2.0):
    CASES.append(dict(id=id, title=title, expected=expected, bug_category=category, statement=statement.strip() + "\n",
                      samples=[{"input": i, "output": o} for i, o in samples], language=language, code=code.strip() + "\n",
                      time_limit_s=time_limit_s, reference=reference.strip() + "\n", generator=generator.strip() + "\n", max_n=max_n))

GEN_HEAD = "import random, sys\nseed, size, exact = map(int, sys.stdin.read().split())\nrng = random.Random(seed)\nn = size if exact else rng.randint(1, size)\n"

# 1 ---------------------------------------------------------------------------
KNAP_ST = """You have n items. Item i has weight w_i and value v_i. Choose a subset of items with total weight at most W and print the maximum total value. Each item may be selected at most once.
Input: the first line has n and W. Each of the next n lines has w_i and v_i.
Output: one integer, the maximum total value.
Constraints: 1 <= n <= 100, 1 <= W <= 100000, 1 <= w_i <= W, 1 <= v_i <= 10^9."""
KNAP_REF = """
import sys
d = sys.stdin.read().split(); n, W = int(d[0]), int(d[1])
dp = [0] * (W + 1)
for i in range(n):
    w, v = int(d[2 + 2 * i]), int(d[3 + 2 * i])
    for c in range(W, w - 1, -1):
        dp[c] = max(dp[c], dp[c - w] + v)
print(dp[W])
"""
KNAP_GEN = GEN_HEAD + """W = rng.randint(1, 10 if size <= 20 else 1000)
print(n, W)
for _ in range(n):
    print(rng.randint(1, W), rng.randint(1, 10 if size <= 20 else 10**9))
"""
KNAP_SAMPLES = [("3 5\n2 3\n3 4\n4 5\n", "7\n"), ("2 3\n4 10\n3 1\n", "1\n")]
case("knapsack_item_reused", "0/1 knapsack: inner loop goes upward", "bug", "dp_state_or_order", KNAP_ST, KNAP_SAMPLES, "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, W; cin >> n >> W;
    vector<long long> dp(W + 1, 0);
    for (int i = 0; i < n; i++) {
        int w; long long v; cin >> w >> v;
        for (int c = w; c <= W; c++) dp[c] = max(dp[c], dp[c - w] + v);
    }
    cout << dp[W] << "\n";
}""", KNAP_REF, KNAP_GEN, max_n=100)
case("knapsack_correct", "0/1 knapsack: correct", "correct", None, KNAP_ST, KNAP_SAMPLES, "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, W; cin >> n >> W;
    vector<long long> dp(W + 1, 0);
    for (int i = 0; i < n; i++) {
        int w; long long v; cin >> w >> v;
        for (int c = W; c >= w; c--) dp[c] = max(dp[c], dp[c - w] + v);
    }
    cout << dp[W] << "\n";
}""", KNAP_REF, KNAP_GEN, max_n=100)

# 2 Kadane -------------------------------------------------------------------
KAD_ST = """Given an array of n integers, print the maximum sum of a non-empty contiguous subarray.
Input: n on the first line, then n integers a_1..a_n.
Output: one integer.
Constraints: 1 <= n <= 200000, -10^9 <= a_i <= 10^9."""
KAD_REF = """
import sys
d = sys.stdin.read().split(); n = int(d[0]); a = list(map(int, d[1:1 + n]))
best = cur = a[0]
for x in a[1:]:
    cur = max(x, cur + x); best = max(best, cur)
print(best)
"""
KAD_GEN = GEN_HEAD + """hi = 10 if size <= 20 else 10**9
print(n)
print(" ".join(str(rng.randint(-hi, hi)) for _ in range(n)))
"""
KAD_SAMPLES = [("5\n1 -2 3 4 -1\n", "7\n"), ("3\n2 -1 2\n", "3\n")]
case("kadane_all_negative", "Max subarray: resets to 0, wrong when all negative", "bug", "edge_case", KAD_ST, KAD_SAMPLES, "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; cin >> n;
    long long best = 0, cur = 0;
    for (int i = 0; i < n; i++) {
        long long x; cin >> x;
        cur = max(0LL, cur + x);
        best = max(best, cur);
    }
    cout << best << "\n";
}""", KAD_REF, KAD_GEN, max_n=200000)
case("kadane_correct", "Max subarray: correct (Python)", "correct", None, KAD_ST, KAD_SAMPLES, "python", """
import sys
def main():
    data = sys.stdin.buffer.read().split()
    n = int(data[0])
    best = cur = int(data[1])
    for i in range(2, n + 1):
        x = int(data[i])
        cur = x if cur < 0 else cur + x
        if cur > best:
            best = cur
    print(best)
main()""", KAD_REF, KAD_GEN, max_n=200000)

# 3 Overflow -------------------------------------------------------------------
SUM_ST = """Given n integers, print their sum.
Input: n, then n integers a_1..a_n.
Output: the sum.
Constraints: 1 <= n <= 200000, 0 <= a_i <= 10^9."""
SUM_REF = "import sys\nd = sys.stdin.read().split(); n = int(d[0]); print(sum(map(int, d[1:1 + n])))\n"
SUM_GEN = GEN_HEAD + """hi = rng.choice([10, 10**9]) if size <= 20 else 10**9
print(n)
print(" ".join(str(rng.randint(0, hi)) for _ in range(n)))
"""
case("sum_int_overflow", "Array sum stored in int", "bug", "integer_overflow", SUM_ST, [("3\n1 2 3\n", "6\n")], "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; cin >> n;
    int s = 0;
    for (int i = 0; i < n; i++) { int x; cin >> x; s += x; }
    cout << s << "\n";
}""", SUM_REF, SUM_GEN, max_n=200000)

# 4 Binary search -------------------------------------------------------------
BS_ST = """You are given a sorted array of n integers and q queries. For each query x, print how many array elements are <= x.
Input: n and q, then n integers in non-decreasing order, then q integers x_j.
Output: q lines, one answer per query.
Constraints: 1 <= n, q <= 200000, |a_i|, |x_j| <= 10^9."""
BS_REF = """
import sys, bisect
d = sys.stdin.read().split(); n, q = int(d[0]), int(d[1])
a = list(map(int, d[2:2 + n])); xs = d[2 + n:2 + n + q]
print("\\n".join(str(bisect.bisect_right(a, int(x))) for x in xs))
"""
BS_GEN = GEN_HEAD + """hi = 10 if size <= 20 else 10**9
q = rng.randint(1, size) if not exact else size
a = sorted(rng.randint(-hi, hi) for _ in range(n))
print(n, q)
print(" ".join(map(str, a)))
print(" ".join(str(rng.randint(-hi - 2, hi + 2)) for _ in range(q)))
"""
case("binary_search_off_by_one", "Count <= x: binary search misses the last element", "bug", "off_by_one", BS_ST,
     [("5 3\n1 2 2 4 7\n2 5 0\n", "3\n4\n0\n")], "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, q; cin >> n >> q;
    vector<long long> a(n); for (auto &x : a) cin >> x;
    while (q--) {
        long long x; cin >> x;
        int lo = 0, hi = n - 1;          // answer = first index with a[i] > x
        while (lo < hi) {
            int mid = (lo + hi) / 2;
            if (a[mid] <= x) lo = mid + 1; else hi = mid;
        }
        cout << lo << "\n";
    }
}""", BS_REF, BS_GEN, max_n=200000)

# 5 Two sum i == j --------------------------------------------------------------
TS_ST = """Given n integers a_1..a_n and an integer k, count pairs (i, j) with i < j and a_i + a_j = k.
Input: first line n and k, second line the n integers.
Output: the number of pairs.
Constraints: 1 <= n <= 200000, |a_i|, |k| <= 10^9."""
TS_REF = """
import sys
from collections import Counter
d = sys.stdin.read().split(); n, k = int(d[0]), int(d[1]); a = list(map(int, d[2:2 + n]))
seen = Counter(); cnt = 0
for x in a:
    cnt += seen[k - x]; seen[x] += 1
print(cnt)
"""
TS_GEN = GEN_HEAD + """hi = 5 if size <= 20 else 10**6
k = rng.randint(-hi, hi)
print(n, k)
print(" ".join(str(rng.randint(-hi, hi)) for _ in range(n)))
"""
TS_SAMPLES = [("4 5\n1 4 2 3\n", "2\n")]
case("two_sum_counts_self_pair", "Pair count: counts i == j when 2*a_i == k", "bug", "edge_case", TS_ST, TS_SAMPLES, "python", """
import sys
from collections import Counter
def main():
    d = sys.stdin.read().split()
    n, k = int(d[0]), int(d[1])
    a = list(map(int, d[2:2 + n]))
    c = Counter(a)
    total = 0
    for x in a:
        total += c[k - x]
    print(total // 2)
main()""", TS_REF, TS_GEN, max_n=200000)
case("two_sum_quadratic", "Pair count: correct but O(n^2)", "slow", "time_complexity", TS_ST, TS_SAMPLES, "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; long long k; cin >> n >> k;
    vector<long long> a(n); for (auto &x : a) cin >> x;
    long long cnt = 0;
    for (int i = 0; i < n; i++)
        for (int j = i + 1; j < n; j++)
            if (a[i] + a[j] == k) cnt++;
    cout << cnt << "\n";
}""", TS_REF, TS_GEN, max_n=200000, time_limit_s=1.0)
case("two_sum_correct", "Pair count: correct hash map", "correct", None, TS_ST, TS_SAMPLES, "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; long long k; cin >> n >> k;
    map<long long, long long> seen; long long cnt = 0;
    for (int i = 0; i < n; i++) { long long x; cin >> x; auto it = seen.find(k - x); if (it != seen.end()) cnt += it->second; seen[x]++; }
    cout << cnt << "\n";
}""", TS_REF, TS_GEN, max_n=200000, time_limit_s=1.0)

# 6 LIS ------------------------------------------------------------------------
LIS_ST = """Print the length of the longest STRICTLY increasing subsequence of an array of n integers.
Input: n, then n integers.
Output: one integer.
Constraints: 1 <= n <= 200000, |a_i| <= 10^9."""
LIS_REF = """
import sys, bisect
d = sys.stdin.read().split(); n = int(d[0]); t = []
for x in map(int, d[1:1 + n]):
    i = bisect.bisect_left(t, x)
    if i == len(t): t.append(x)
    else: t[i] = x
print(len(t))
"""
LIS_GEN = GEN_HEAD + """hi = 4 if size <= 20 else 10**9
print(n)
print(" ".join(str(rng.randint(-hi, hi)) for _ in range(n)))
"""
LIS_SAMPLES = [("6\n10 9 2 5 3 7\n", "3\n")]
case("lis_upper_bound", "LIS: upper_bound makes it non-strict", "bug", "wrong_algorithm", LIS_ST, LIS_SAMPLES, "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; cin >> n;
    vector<long long> t;
    for (int i = 0; i < n; i++) {
        long long x; cin >> x;
        auto it = upper_bound(t.begin(), t.end(), x);
        if (it == t.end()) t.push_back(x); else *it = x;
    }
    cout << t.size() << "\n";
}""", LIS_REF, LIS_GEN, max_n=200000)
case("lis_correct", "LIS: correct lower_bound", "correct", None, LIS_ST, LIS_SAMPLES, "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; cin >> n;
    vector<long long> t;
    for (int i = 0; i < n; i++) {
        long long x; cin >> x;
        auto it = lower_bound(t.begin(), t.end(), x);
        if (it == t.end()) t.push_back(x); else *it = x;
    }
    cout << t.size() << "\n";
}""", LIS_REF, LIS_GEN, max_n=200000)

# 7 Multi-test reset -----------------------------------------------------------
MT_ST = """There are t test cases. In each, you get n integers; print the number of DISTINCT values among them.
Input: t, then for each test case n followed by n integers.
Output: t lines.
Constraints: 1 <= t <= 10^4, 1 <= n, sum of n <= 200000, 1 <= a_i <= 100."""
MT_REF = """
import sys
d = sys.stdin.read().split(); t = int(d[0]); p = 1; out = []
for _ in range(t):
    n = int(d[p]); p += 1
    out.append(str(len(set(d[p:p + n])))); p += n
print("\\n".join(out))
"""
MT_GEN = GEN_HEAD + """t = rng.randint(1, max(1, n))
print(t)
for _ in range(t):
    m = rng.randint(1, max(1, n // t))
    print(m)
    print(" ".join(str(rng.randint(1, 6)) for _ in range(m)))
"""
case("multitest_no_reset", "Distinct count: seen[] not cleared between test cases", "bug", "uninitialized_or_reset", MT_ST,
     [("1\n5\n1 2 2 3 1\n", "3\n")], "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
bool seen[101];
int main() {
    int t; cin >> t;
    while (t--) {
        int n; cin >> n; int cnt = 0;
        for (int i = 0; i < n; i++) { int x; cin >> x; if (!seen[x]) { seen[x] = true; cnt++; } }
        cout << cnt << "\n";
    }
}""", MT_REF, MT_GEN, max_n=200000)

# 8 Greedy coins -------------------------------------------------------------
COIN_ST = """Given m coin denominations (unlimited supply of each) and an amount S, print the minimum number of coins with total exactly S, or -1 if impossible.
Input: m and S, then m distinct denominations.
Output: one integer.
Constraints: 1 <= m <= 100, 1 <= S <= 100000, 1 <= c_i <= 100000."""
COIN_REF = """
import sys
d = sys.stdin.read().split(); m, S = int(d[0]), int(d[1]); cs = list(map(int, d[2:2 + m]))
INF = float('inf'); dp = [0] + [INF] * S
for s in range(1, S + 1):
    for c in cs:
        if c <= s and dp[s - c] + 1 < dp[s]: dp[s] = dp[s - c] + 1
print(dp[S] if dp[S] < INF else -1)
"""
COIN_GEN = GEN_HEAD + """S = rng.randint(1, 30 if size <= 20 else 100000)
cs = rng.sample(range(1, (12 if size <= 20 else 100000) + 1), min(n, 12 if size <= 20 else n))
print(len(cs), S)
print(" ".join(map(str, cs)))
"""
case("coin_change_greedy", "Min coins: greedy by largest coin", "bug", "wrong_greedy", COIN_ST,
     [("3 11\n1 2 5\n", "3\n")], "python", """
import sys
def main():
    d = sys.stdin.read().split()
    m, S = int(d[0]), int(d[1])
    coins = sorted(map(int, d[2:2 + m]), reverse=True)
    count = 0
    for c in coins:
        count += S // c
        S %= c
    print(count if S == 0 else -1)
main()""", COIN_REF, COIN_GEN, max_n=100)

# 9 Activity selection -------------------------------------------------------------
ACT_ST = """There are n meetings, meeting i occupies the time interval [s_i, e_i). Print the maximum number of meetings that can be attended without overlap (a meeting may start exactly when another ends).
Input: n, then n lines s_i e_i.
Output: one integer.
Constraints: 1 <= n <= 200000, 0 <= s_i < e_i <= 10^9."""
ACT_REF = """
import sys
d = sys.stdin.read().split(); n = int(d[0])
iv = sorted(((int(d[1 + 2 * i]), int(d[2 + 2 * i])) for i in range(n)), key=lambda p: p[1])
cnt, end = 0, -1
for s, e in iv:
    if s >= end: cnt += 1; end = e
print(cnt)
"""
ACT_GEN = GEN_HEAD + """hi = 12 if size <= 20 else 10**9
print(n)
for _ in range(n):
    s = rng.randint(0, hi - 1); print(s, rng.randint(s + 1, hi))
"""
case("activity_sort_by_start", "Interval scheduling: sorted by start time", "bug", "wrong_greedy", ACT_ST,
     [("3\n1 3\n2 5\n4 6\n", "2\n")], "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; cin >> n;
    vector<pair<long long,long long>> v(n);
    for (auto &p : v) cin >> p.first >> p.second;
    sort(v.begin(), v.end());
    int cnt = 0; long long end = -1;
    for (auto &p : v) if (p.first >= end) { cnt++; end = p.second; }
    cout << cnt << "\n";
}""", ACT_REF, ACT_GEN, max_n=200000)

# 10 Prefix sums ---------------------------------------------------------------
PS_ST = """Given an array a_1..a_n and q queries (l, r), print a_l + ... + a_r for each query (1-indexed, inclusive).
Input: n and q, then n integers, then q lines l r.
Output: q lines.
Constraints: 1 <= n, q <= 100000, |a_i| <= 10^9, 1 <= l <= r <= n."""
PS_REF = """
import sys
d = sys.stdin.read().split(); n, q = int(d[0]), int(d[1])
pre = [0]
for x in d[2:2 + n]: pre.append(pre[-1] + int(x))
out = []; p = 2 + n
for _ in range(q):
    l, r = int(d[p]), int(d[p + 1]); p += 2; out.append(str(pre[r] - pre[l - 1]))
print("\\n".join(out))
"""
PS_GEN = GEN_HEAD + """hi = 10 if size <= 20 else 10**9
q = size if exact else rng.randint(1, size)
print(n, q)
print(" ".join(str(rng.randint(-hi, hi)) for _ in range(n)))
for _ in range(q):
    l = rng.randint(1, n); print(l, rng.randint(l, n))
"""
case("prefix_sum_off_by_one", "Range sum: pre[r] - pre[l] instead of pre[l-1]", "bug", "off_by_one", PS_ST,
     [("3 1\n1 2 3\n1 3\n", "6\n")], "python", """
import sys
def main():
    d = sys.stdin.read().split()
    n, q = int(d[0]), int(d[1])
    pre = [0]
    for x in d[2:2 + n]:
        pre.append(pre[-1] + int(x))
    out = []
    p = 2 + n
    for _ in range(q):
        l, r = int(d[p]), int(d[p + 1]); p += 2
        out.append(str(pre[r] - pre[l] + (pre[1] if l == 1 else 0)))
    print("\\n".join(out))
main()""", PS_REF, PS_GEN, max_n=100000)
case("range_sum_naive", "Range sum: correct but O(n*q)", "slow", "time_complexity", PS_ST,
     [("3 1\n1 2 3\n1 3\n", "6\n")], "python", """
import sys
def main():
    d = sys.stdin.read().split()
    n, q = int(d[0]), int(d[1])
    a = list(map(int, d[2:2 + n]))
    out = []
    p = 2 + n
    for _ in range(q):
        l, r = int(d[p]), int(d[p + 1]); p += 2
        s = 0
        for i in range(l - 1, r):
            s += a[i]
        out.append(str(s))
    print("\\n".join(out))
main()""", PS_REF, PS_GEN, max_n=100000, time_limit_s=1.0)

# 11 Negative modulo -----------------------------------------------------------
MOD_ST = """Given n integers, print (a_1 - a_2 - a_3 - ... - a_n) modulo 1000000007, as a value in [0, 1000000007).
Input: n, then n integers.
Output: one integer.
Constraints: 1 <= n <= 200000, 0 <= a_i <= 10^9."""
MOD_REF = """
import sys
d = sys.stdin.read().split(); n = int(d[0]); a = list(map(int, d[1:1 + n]))
print((a[0] - sum(a[1:])) % 1000000007)
"""
MOD_GEN = GEN_HEAD + """hi = 10 if size <= 20 else 10**9
print(n)
print(" ".join(str(rng.randint(0, hi)) for _ in range(n)))
"""
case("negative_modulo", "Modular difference: % gives a negative result in C++", "bug", "edge_case", MOD_ST,
     [("2\n10 3\n", "7\n")], "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
const long long MOD = 1000000007;
int main() {
    int n; cin >> n;
    long long r; cin >> r; r %= MOD;
    for (int i = 1; i < n; i++) { long long x; cin >> x; r = (r - x) % MOD; }
    cout << r << "\n";
}""", MOD_REF, MOD_GEN, max_n=200000)

# 12 Grid paths obstacle --------------------------------------------------------
GRID_ST = """A grid has n rows and m columns; '.' is free and '#' is blocked. Count the paths from the top-left to the bottom-right cell moving only right or down through free cells, modulo 1000000007. If the start or end cell is blocked the answer is 0.
Input: n and m, then n lines of m characters.
Output: one integer.
Constraints: 1 <= n, m <= 1000."""
GRID_REF = """
import sys
d = sys.stdin.read().split(); n, m = int(d[0]), int(d[1]); g = d[2:2 + n]; M = 10**9 + 7
dp = [[0] * m for _ in range(n)]
for i in range(n):
    for j in range(m):
        if g[i][j] == '#': continue
        if i == 0 and j == 0: dp[i][j] = 1; continue
        dp[i][j] = ((dp[i - 1][j] if i else 0) + (dp[i][j - 1] if j else 0)) % M
print(dp[n - 1][m - 1])
"""
GRID_GEN = GEN_HEAD + """m = rng.randint(1, size) if not exact else size
p = rng.choice([0.1, 0.3])
print(n, m)
for _ in range(n):
    print("".join('#' if rng.random() < p else '.' for _ in range(m)))
"""
case("grid_blocked_start", "Grid paths: start cell is set to 1 even if blocked", "bug", "edge_case", GRID_ST,
     [("2 2\n..\n..\n", "2\n"), ("2 2\n.#\n#.\n", "0\n")], "python", """
import sys
def main():
    d = sys.stdin.read().split()
    n, m = int(d[0]), int(d[1])
    g = d[2:2 + n]
    MOD = 10**9 + 7
    dp = [[0] * m for _ in range(n)]
    dp[0][0] = 1
    for i in range(n):
        for j in range(m):
            if (i == 0 and j == 0) or g[i][j] == '#':
                continue
            up = dp[i - 1][j] if i else 0
            left = dp[i][j - 1] if j else 0
            dp[i][j] = (up + left) % MOD
    print(dp[n - 1][m - 1])
main()""", GRID_REF, GRID_GEN, max_n=1000)

# 13 Palindromic substrings ---------------------------------------------------------
PAL_ST = """Count the palindromic substrings of a string s (substrings at different positions count separately).
Input: one line, the string s of lowercase letters.
Output: one integer.
Constraints: 1 <= |s| <= 5000."""
PAL_REF = """
s = input().strip(); n = len(s); c = 0
for center in range(2 * n - 1):
    l, r = center // 2, center // 2 + center % 2
    while l >= 0 and r < n and s[l] == s[r]: c += 1; l -= 1; r += 1
print(c)
"""
PAL_GEN = GEN_HEAD + """alpha = "ab" if size <= 20 else "abc"
print("".join(rng.choice(alpha) for _ in range(n)))
"""
case("palindromes_odd_only", "Palindromic substrings: only odd-length centers", "bug", "wrong_algorithm", PAL_ST,
     [("abc\n", "3\n")], "cpp", r"""
#include <bits/stdc++.h>
using namespace std;
int main() {
    string s; cin >> s; int n = s.size(); long long c = 0;
    for (int i = 0; i < n; i++) {
        int l = i, r = i;
        while (l >= 0 && r < n && s[l] == s[r]) { c++; l--; r++; }
    }
    cout << c << "\n";
}""", PAL_REF, PAL_GEN, max_n=5000)

# 14 BFS on weighted graph -----------------------------------------------------------
SP_ST = """An undirected graph has n vertices and m edges, each with weight 1 or 2. Print the shortest distance from vertex 1 to vertex n, or -1 if unreachable.
Input: n and m, then m lines u v w.
Output: one integer.
Constraints: 2 <= n <= 100000, 0 <= m <= 200000, w in {1, 2}."""
SP_REF = """
import sys, heapq
d = sys.stdin.read().split(); n, m = int(d[0]), int(d[1]); adj = [[] for _ in range(n + 1)]
for i in range(m):
    u, v, w = int(d[2 + 3 * i]), int(d[3 + 3 * i]), int(d[4 + 3 * i]); adj[u].append((v, w)); adj[v].append((u, w))
dist = [None] * (n + 1); dist[1] = 0; pq = [(0, 1)]
while pq:
    du, u = heapq.heappop(pq)
    if du > dist[u]: continue
    for v, w in adj[u]:
        if dist[v] is None or du + w < dist[v]: dist[v] = du + w; heapq.heappush(pq, (dist[v], v))
print(dist[n] if dist[n] is not None else -1)
"""
SP_GEN = GEN_HEAD + """n = max(2, n)
m = rng.randint(0, min(3 * n, n * (n - 1) // 2 + 2))
print(n, m)
for _ in range(m):
    u = rng.randint(1, n); v = rng.randint(1, n)
    while v == u: v = rng.randint(1, n)
    print(u, v, rng.randint(1, 2))
"""
case("bfs_weighted_graph", "Shortest path: plain BFS ignores weights", "bug", "wrong_algorithm", SP_ST,
     [("3 2\n1 2 1\n2 3 1\n", "2\n")], "python", """
import sys
from collections import deque
def main():
    d = sys.stdin.read().split()
    n, m = int(d[0]), int(d[1])
    adj = [[] for _ in range(n + 1)]
    for i in range(m):
        u, v, w = int(d[2 + 3 * i]), int(d[3 + 3 * i]), int(d[4 + 3 * i])
        adj[u].append((v, w)); adj[v].append((u, w))
    dist = [-1] * (n + 1)
    dist[1] = 0
    q = deque([1])
    while q:
        u = q.popleft()
        for v, w in adj[u]:
            if dist[v] == -1:
                dist[v] = dist[u] + w
                q.append(v)
    print(dist[n])
main()""", SP_REF, SP_GEN, max_n=100000)

# 15 Python correct too: grid ---------------------------------------------------------
case("grid_correct", "Grid paths: correct", "correct", None, GRID_ST,
     [("2 2\n..\n..\n", "2\n"), ("2 2\n.#\n#.\n", "0\n")], "python", GRID_REF, GRID_REF, GRID_GEN, max_n=1000)

for c in CASES:
    (OUT / f"{c['id']}.json").write_text(json.dumps(c, indent=2) + "\n")
print(len(CASES), "cases:", {e: sum(c['expected'] == e for c in CASES) for e in ("bug", "slow", "correct")})
