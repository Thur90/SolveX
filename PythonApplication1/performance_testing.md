# SolveX Performance Testing

**Testing Tool:** Browser Developer Tools – Network

**Environment:** Local development environment

Each selected page was tested three times to measure HTTP response time.

| Page | Test 1 (ms) | Test 2 (ms) | Test 3 (ms) | Average (ms) | HTTP Status |
|---|---:|---:|---:|---:|---:|
| Login Page | 14 | 33 | 11 | 19.33 | 200 |
| Customer Dashboard | 78 | 152 | 84 | 104.67 | 200 |
| Submit Complaint | 15 | 17 | 74 | 35.33 | 200 |
| My Complaints | 78 | 78 | 113 | 89.67 | 200 |
| Admin Dashboard | 181 | 129 | 156 | 155.33 | 200 |

All tested pages returned HTTP status 200 and achieved average response times below 200 ms in the local environment.

Concurrent-user load testing was not conducted.