#!/usr/bin/env bash
# Bisection script to find which Vitest file creates unwanted files or state pollution.
# Usage: ./find-polluter.sh <file_or_dir_to_check> [test_glob]
# Example: ./find-polluter.sh 'output/undefined' 'tests/*.test.ts'

set -e

if [ $# -lt 1 ]; then
  echo "Usage: $0 <file_to_check> [test_pattern]"
  echo "Example: $0 'output/test_pollution' 'tests/*.test.ts'"
  exit 1
fi

POLLUTION_CHECK="$1"
TEST_PATTERN="${2:-tests/*.test.ts}"

echo "🔍 Searching for test that creates: $POLLUTION_CHECK"
echo "Test pattern: $TEST_PATTERN"
echo ""

TEST_FILES=$(find . -path "./$TEST_PATTERN" -o -path "$TEST_PATTERN" | sort -u)
TOTAL=$(echo "$TEST_FILES" | grep -c . || true)

echo "Found $TOTAL test files"
echo ""

COUNT=0
for TEST_FILE in $TEST_FILES; do
  COUNT=$((COUNT + 1))

  if [ -e "$POLLUTION_CHECK" ]; then
    echo "⚠️  Pollution already exists before test $COUNT/$TOTAL ($TEST_FILE)"
    exit 1
  fi

  echo "[$COUNT/$TOTAL] Testing: $TEST_FILE"
  npx vitest run "$TEST_FILE" > /dev/null 2>&1 || true

  if [ -e "$POLLUTION_CHECK" ]; then
    echo ""
    echo "🎯 FOUND POLLUTER!"
    echo "   Test: $TEST_FILE"
    echo "   Created: $POLLUTION_CHECK"
    ls -la "$POLLUTION_CHECK"
    exit 1
  fi
done

echo ""
echo "✅ No polluter found — all tests clean!"
exit 0

