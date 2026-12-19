"""Hand-written programs for tests: the 0/1 knapsack running example."""

KNAPSACK_STATEMENT = """\
You have n items. Item i has weight w_i and value v_i. Choose a subset of
items with total weight at most W and print the maximum total value.
Each item may be selected at most once.

Input: the first line has n and W. Each of the next n lines has w_i and v_i.
Output: one integer, the maximum total value.
Constraints: 1 <= n <= 100, 1 <= W <= 100000, 1 <= w_i <= W, 1 <= v_i <= 10^9.
"""

KNAPSACK_SAMPLES = [
    {"input": "3 5\n2 3\n3 4\n4 5\n", "output": "7\n"},
    {"input": "2 3\n4 10\n3 1\n", "output": "1\n"},
]

# Bug: the inner loop goes UP, so one item can be used many times.
KNAPSACK_BUGGY_CPP = """\
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n, W; cin >> n >> W;
    vector<long long> dp(W + 1, 0);
    for (int i = 0; i < n; i++) {
        int w; long long v; cin >> w >> v;
        for (int c = w; c <= W; c++) dp[c] = max(dp[c], dp[c - w] + v);
    }
    cout << dp[W] << "\\n";
}
"""

KNAPSACK_FIXED_CPP = KNAPSACK_BUGGY_CPP.replace(
    "for (int c = w; c <= W; c++)", "for (int c = W; c >= w; c--)"
)

# Same bug plus int overflow-free but quadratic-ish slow solution for TLE tests.
KNAPSACK_ORACLE_PY = """\
import sys
from itertools import combinations
def main():
    data = sys.stdin.read().split()
    n, W = int(data[0]), int(data[1])
    items = [(int(data[2 + 2 * i]), int(data[3 + 2 * i])) for i in range(n)]
    best = 0
    for mask in range(1 << n):
        w = v = 0
        for i in range(n):
            if mask >> i & 1:
                w += items[i][0]; v += items[i][1]
        if w <= W:
            best = max(best, v)
    print(best)
main()
"""

KNAPSACK_GENERATOR_PY = """\
import random, sys
seed, size, exact = map(int, sys.stdin.read().split())
rng = random.Random(seed)
n = size if exact else rng.randint(1, size)
W = rng.randint(1, 10)
print(n, W)
for _ in range(n):
    print(rng.randint(1, W), rng.randint(1, 10))
"""

# A separate problem for the complexity probe: count pairs with a[i] + a[j] == k.
PAIRS_STATEMENT = """\
Given n integers a_1..a_n and an integer k, count pairs (i, j) with i < j and
a_i + a_j = k.
Input: first line n and k, second line the n integers.
Output: the number of pairs.
Constraints: 1 <= n <= 200000, |a_i|, |k| <= 10^9.
"""

PAIRS_SLOW_CPP = """\
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; long long k; cin >> n >> k;
    vector<long long> a(n); for (auto &x : a) cin >> x;
    long long cnt = 0;
    for (int i = 0; i < n; i++)
        for (int j = i + 1; j < n; j++)
            if (a[i] + a[j] == k) cnt++;
    cout << cnt << "\\n";
}
"""

PAIRS_FAST_CPP = """\
#include <bits/stdc++.h>
using namespace std;
int main() {
    int n; long long k; cin >> n >> k;
    unordered_map<long long, long long> seen; seen.reserve(n * 2);
    long long cnt = 0;
    for (int i = 0; i < n; i++) { long long x; cin >> x; auto it = seen.find(k - x); if (it != seen.end()) cnt += it->second; seen[x]++; }
    cout << cnt << "\\n";
}
"""

PAIRS_ORACLE_PY = """\
import sys
d = sys.stdin.read().split(); n, k = int(d[0]), int(d[1]); a = list(map(int, d[2:2 + n]))
print(sum(1 for i in range(n) for j in range(i + 1, n) if a[i] + a[j] == k))
"""

PAIRS_GENERATOR_PY = """\
import random, sys
seed, size, exact = map(int, sys.stdin.read().split())
rng = random.Random(seed)
n = size if exact else rng.randint(1, size)
hi = 5 if size <= 20 else 10**6
k = rng.randint(-hi, hi)
print(n, k)
print(" ".join(str(rng.randint(-hi, hi)) for _ in range(n)))
"""
