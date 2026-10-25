#!/usr/bin/env bash
# Build script for KMB-Hof-Creator on Linux
# Run from project root: ./build_linux.sh

set -e  # Exit on error

echo "=== KMB-Hof-Creator Linux Build Script ==="
echo ""

# Check Python installation
echo "Checking Python installation..."
if ! command -v python3 &> /dev/null; then
    echo "ERROR: python3 not found in PATH"
    echo "Please install Python 3.11+ from your package manager"
    exit 1
fi

PYTHON_VERSION=$(python3 --version)
echo "Found: $PYTHON_VERSION"

# Extract major and minor version
MAJOR=$(python3 -c "import sys; print(sys.version_info.major)")
MINOR=$(python3 -c "import sys; print(sys.version_info.minor)")

if [ "$MAJOR" -lt 3 ] || ([ "$MAJOR" -eq 3 ] && [ "$MINOR" -lt 11 ]); then
    echo "ERROR: Python 3.11+ required, found $PYTHON_VERSION"
    exit 1
fi

# Check if virtual environment exists
if [ -d ".venv" ]; then
    echo "Activating existing virtual environment..."
    source .venv/bin/activate
else
    echo "Creating virtual environment..."
    python3 -m venv .venv
    source .venv/bin/activate
    
    echo "Installing dependencies..."
    pip install --upgrade pip
    pip install -r requirements.txt
fi

# Clean previous build
echo ""
echo "Cleaning previous build..."
rm -rf build dist

# Run tests
echo ""
echo "Running tests..."
python -m pytest -q
if [ $? -ne 0 ]; then
    echo "ERROR: Tests failed"
    exit 1
fi
echo "Tests passed!"

# Build with PyInstaller
echo ""
echo "Building with PyInstaller..."
pyinstaller KMB-Hof-Creator.spec --clean
if [ $? -ne 0 ]; then
    echo "ERROR: Build failed"
    exit 1
fi

# Verify build
echo ""
echo "Verifying build..."
EXEC_PATH="dist/KMB-Hof-Creator/KMB-Hof-Creator"
if [ -f "$EXEC_PATH" ]; then
    echo "Build successful!"
    echo ""
    echo "Executable: $EXEC_PATH"
    echo "Distribution folder: dist/KMB-Hof-Creator/"
    
    # Make executable
    chmod +x "$EXEC_PATH"
else
    echo "ERROR: Executable not found at $EXEC_PATH"
    exit 1
fi

# Check for UI files
echo ""
echo "Verifying UI files..."
UI_FILES=("Welc.ui" "HOFView.ui" "Generation.ui" "AddTermini.ui" "AddRouteEntry.ui" "AddDDU.ui" "AddBusStop.ui" "ReviewUnresolved.ui")
MISSING_FILES=()

for ui_file in "${UI_FILES[@]}"; do
    ui_path="dist/KMB-Hof-Creator/$ui_file"
    if [ -f "$ui_path" ]; then
        echo "  ✓ $ui_file"
    else
        echo "  ✗ $ui_file MISSING"
        MISSING_FILES+=("$ui_file")
    fi
done

if [ ${#MISSING_FILES[@]} -gt 0 ]; then
    echo ""
    echo "WARNING: Some UI files are missing from the distribution"
    echo "Missing files: ${MISSING_FILES[*]}"
fi

# Check for termini.json
TERMINI_PATH="dist/KMB-Hof-Creator/app/kmb_hof/assets/termini.json"
if [ -f "$TERMINI_PATH" ]; then
    echo "  ✓ termini.json"
else
    echo "  ✗ termini.json MISSING"
fi

echo ""
echo "=== Build Complete ==="
echo ""
echo "To run the application:"
echo "  cd dist/KMB-Hof-Creator"
echo "  ./KMB-Hof-Creator"
echo ""
echo "To create a release package:"
echo "  tar -czf KMB-Hof-Creator-Linux.tar.gz -C dist KMB-Hof-Creator"
