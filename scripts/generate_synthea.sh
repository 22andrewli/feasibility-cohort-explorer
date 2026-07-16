#!/usr/bin/env bash
# Generate a synthetic patient population with Synthea (CSV export).
#
# Usage: scripts/generate_synthea.sh <population> [output_dir]
# Example: scripts/generate_synthea.sh 100000
#
# Requires a modern JDK (11+). On macOS: brew install openjdk
set -euo pipefail

POPULATION="${1:?usage: generate_synthea.sh <population> [output_dir]}"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTPUT_DIR="${2:-$REPO_ROOT/output}"
JAR="$REPO_ROOT/synthea/synthea-with-dependencies.jar"

# Prefer Homebrew OpenJDK over an ancient system Java
if [ -x "/opt/homebrew/opt/openjdk/bin/java" ]; then
  JAVA="/opt/homebrew/opt/openjdk/bin/java"
elif [ -x "/usr/local/opt/openjdk/bin/java" ]; then
  JAVA="/usr/local/opt/openjdk/bin/java"
else
  JAVA="java"
fi

echo "Using java: $JAVA ($($JAVA -version 2>&1 | head -1))"
echo "Generating $POPULATION patients -> $OUTPUT_DIR"

"$JAVA" -Xmx8g -jar "$JAR" \
  -p "$POPULATION" \
  --exporter.csv.export true \
  --exporter.csv.included_files "patients.csv,conditions.csv,medications.csv,observations.csv" \
  --exporter.fhir.export false \
  --exporter.hospital.fhir.export false \
  --exporter.practitioner.fhir.export false \
  --exporter.baseDirectory "$OUTPUT_DIR" \
  --generate.log_patients.detail none

echo "Done. CSVs in $OUTPUT_DIR/csv"
