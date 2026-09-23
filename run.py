import os
import sys
import uvicorn

# Ensure Code directory is in python path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

if __name__ == "__main__":
    print("=" * 70)
    print("🚀 PANETRA - Decision Intelligence Engine for Perishable Produce DC")
    print("🏆 Duluin Innovation Summit 2026 Prototype")
    print("📍 Dashboard Web UI : http://localhost:8000")
    print("📖 Dokumentasi API  : http://localhost:8000/docs")
    print("=" * 70)
    uvicorn.run("api.main:app", host="0.0.0.0", port=8000, reload=True)
