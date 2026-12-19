// The running example: 0/1 knapsack where the inner loop goes upward.
export const EXAMPLE = {
  statement: `You have n items. Item i has weight w_i and value v_i. Choose a subset of items with total weight at most W and print the maximum total value. Each item may be selected at most once.
Input: the first line has n and W. Each of the next n lines has w_i and v_i.
Output: one integer, the maximum total value.
Constraints: 1 <= n <= 100, 1 <= W <= 100000, 1 <= w_i <= W, 1 <= v_i <= 10^9.`,
  samples: [
    { input: "3 5\n2 3\n3 4\n4 5\n", output: "7\n" },
    { input: "2 3\n4 10\n3 1\n", output: "1\n" },
  ],
  language: "cpp",
  timeLimit: 2,
  code: `#include <bits/stdc++.h>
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
`,
};
