#!/bin/bash
# Gist smoke test — run after any code change
cd "$(dirname "$0")"
PASS=0; FAIL=0

check() {
    local desc="$1"; shift
    if eval "$@" > /dev/null 2>&1; then
        echo "  ✓ $desc"; PASS=$((PASS + 1))
    else
        echo "  ✗ $desc"; FAIL=$((FAIL + 1))
    fi
}

BASE="http://localhost:8006"

echo "Gist Smoke Test"
echo "================"

echo ""
echo "Health & Frontend:"
check "Health endpoint" "curl -sf $BASE/health | grep -q ok"
check "Frontend loads" "curl -sf $BASE/ | grep -q Gist"
check "JS loads" "curl -sf $BASE/app.js | grep -q API_BASE"
check "CSS loads" "curl -sf $BASE/style.css | grep -q split-view"
check "Manifest loads" "curl -sf $BASE/manifest.json | grep -q Gist"
check "Service worker loads" "curl -sf $BASE/sw.js | grep -q CACHE_NAME"

echo ""
echo "Security Headers:"
HEADERS=$(curl -sI "$BASE/")
check "CSP header present" "echo '$HEADERS' | grep -qi content-security-policy"
check "X-Frame-Options" "echo '$HEADERS' | grep -qi x-frame-options"
check "X-Content-Type-Options" "echo '$HEADERS' | grep -qi x-content-type-options"
check "Referrer-Policy" "echo '$HEADERS' | grep -qi referrer-policy"
check "script-src has no unsafe-inline" "echo '$HEADERS' | grep -i 'content-security-policy' | grep -oP 'script-src[^;]+' | grep -qv unsafe-inline"

echo ""
echo "API Endpoints:"
check "Create session" "curl -sf -X POST $BASE/api/sessions -H 'Content-Type: application/json' -d '{}' | grep -q session_id"
check "List sessions" "curl -sf $BASE/api/sessions | grep -q '\['"

echo ""
echo "Input Validation:"
check "Invalid speaker rejected" "curl -s -o /dev/null -w '%{http_code}' -X POST '$BASE/api/interpret' -F 'session_id=test' -F 'speaker=hacker' -F 'audio=@/dev/null' | grep -q 400"

echo ""
echo "Python Imports:"
check "Backend imports clean" "cd backend && ../.venv/bin/python -c 'import main; import interpreter; import storage; import models'"

echo ""
echo "================"
echo "Results: $PASS passed, $FAIL failed out of $((PASS + FAIL))"
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
