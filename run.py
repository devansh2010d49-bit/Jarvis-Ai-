# run.py (root)
import multiprocessing, threading, subprocess, time, sys, os

def run_server():
    os.chdir("server")
    subprocess.run([sys.executable, "jarvis_server.py"])

def run_client():
    os.chdir("client")
    subprocess.run([sys.executable, "main.py"])

def run_service():
    """Background service for wake word on Android"""
    os.chdir("server")
    subprocess.run([sys.executable, "jarvis_service.py"])

if __name__ == "__main__":
    # Start server
    server_process = multiprocessing.Process(target=run_server)
    server_process.start()
    time.sleep(2)  # ensure server is up

    # Start background service as daemon
    service_thread = threading.Thread(target=run_service)
    service_thread.daemon = True
    service_thread.start()

    try:
        # Run client UI
        run_client()
    finally:
        server_process.terminate()