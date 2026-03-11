from eth_account import Account
import threading
import queue
import time
import sys
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import atexit
import signal

# Donation addresses
DONATION = {
    'BTC': '1KXC97L95UW9V44YgMsg2EPz2eZqoY8mSS',
    'ETH': '0xD11F623Bd4d336EC1DD673bDeDeB1e3A374BCbb9',
    'TON': 'EQDzaTNeW9YuGxCpWa6kTLziqi52O7OtoliSq4n2TGn8Qc2z'
}

class ProgressBar:
    """Class for managing progress bar"""
    def __init__(self, total):
        self.total = total
        self.processed = 0
        self.failed = 0
        self.start_time = time.time()
        self.last_update_time = 0
        self.update_interval = 0.3
        self.last_speed = 0
        self.last_percent = 0
        self._stop_flag = False
        
    def update(self, processed_delta=1, failed_delta=0):
        """Updates counters"""
        self.processed += processed_delta
        self.failed += failed_delta
        
        current_time = time.time()
        if current_time - self.last_update_time >= self.update_interval:
            self.display()
            self.last_update_time = current_time
            
    def display(self):
        """Displays current progress"""
        if self._stop_flag:
            return
            
        percent = (self.processed / self.total) * 100 if self.total > 0 else 0
        
        elapsed = time.time() - self.start_time
        if elapsed > 0:
            current_speed = self.processed / elapsed
            self.last_speed = self.last_speed * 0.7 + current_speed * 0.3
        
        if self.processed > 0 and self.last_speed > 0:
            remaining = (self.total - self.processed) / self.last_speed
            if remaining < 60:
                remaining_str = f"{remaining:.0f}s"
            elif remaining < 3600:
                remaining_str = f"{remaining/60:.0f}m"
            else:
                remaining_str = f"{remaining/3600:.0f}h"
        else:
            remaining_str = "---"
        
        bar_length = 20
        filled = int(bar_length * percent / 100)
        bar = '█' * filled + '░' * (bar_length - filled)
        
        status = f"\r[{bar}] {percent:5.1f}% | {self.processed}/{self.total} "
        status += f"| ✗:{self.failed} | {self.last_speed:5.0f}/s | ⏳{remaining_str}"
        
        sys.stdout.write(status.ljust(80))
        sys.stdout.flush()
        
    def finish(self):
        """Finishes progress display"""
        self._stop_flag = True
        self.display()
        print()

def private_key_to_address(private_key_hex):
    """Converts private key to Ethereum address"""
    try:
        private_key_hex = private_key_hex.strip()
        if len(private_key_hex) != 64:
            return None
        
        private_key_bytes = bytes.fromhex(private_key_hex)
        account = Account.from_key(private_key_bytes)
        return account.address.lower()
    except Exception as e:
        return None

def process_chunk(chunk, chunk_id, temp_dir):
    """Processes a chunk of keys and saves to a temporary file"""
    results = []
    error_count = 0
    success_count = 0
    
    for pk in chunk:
        address = private_key_to_address(pk)
        if address:
            results.append(address)
            success_count += 1
        else:
            results.append("ERROR")
            error_count += 1
    
    # Save chunk to temporary file
    temp_file = os.path.join(temp_dir, f"chunk_{chunk_id}.tmp")
    try:
        with open(temp_file, 'w', encoding='utf-8') as f:
            for address in results:
                f.write(address + '\n')
    except Exception as e:
        print(f"\nError saving chunk {chunk_id}: {e}")
    
    return success_count, error_count, len(chunk), temp_file

def safe_write_file(filename, content, mode='w'):
    """Safely writes to file with error handling"""
    try:
        # First write to a temporary file
        temp_filename = filename + '.tmp'
        with open(temp_filename, mode, encoding='utf-8') as f:
            if isinstance(content, list):
                for line in content:
                    f.write(str(line) + '\n')
            else:
                f.write(str(content))
        
        # Rename temporary file to target
        if os.path.exists(filename):
            backup_filename = filename + '.bak'
            if os.path.exists(backup_filename):
                os.remove(backup_filename)
            os.rename(filename, backup_filename)
        
        os.rename(temp_filename, filename)
        
        # Remove backup if successful
        backup_filename = filename + '.bak'
        if os.path.exists(backup_filename):
            os.remove(backup_filename)
            
        return True
    except Exception as e:
        print(f"\nCRITICAL ERROR writing {filename}: {e}")
        print("Attempting to save data to emergency file...")
        try:
            emergency_file = f"emergency_{os.path.basename(filename)}"
            with open(emergency_file, 'w', encoding='utf-8') as f:
                if isinstance(content, list):
                    f.writelines([str(line) + '\n' for line in content])
                else:
                    f.write(str(content))
            print(f"Data saved to {emergency_file}")
        except:
            print("Failed to save even to emergency file!")
        return False

def cleanup_temp_files(temp_dir):
    """Cleanup temporary files"""
    try:
        if os.path.exists(temp_dir):
            for file in os.listdir(temp_dir):
                os.remove(os.path.join(temp_dir, file))
            os.rmdir(temp_dir)
    except:
        pass

def signal_handler(signum, frame):
    """Signal handler for graceful termination"""
    print("\n\nInterrupt signal received. Shutting down...")
    sys.exit(1)

def main():
    print("=" * 60)
    print("Ethereum Private Key Converter (SAFE VERSION)")
    print("=" * 60)
    
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Create temporary directory
    temp_dir = "temp_addresses_" + str(int(time.time()))
    try:
        os.makedirs(temp_dir, exist_ok=True)
        atexit.register(cleanup_temp_files, temp_dir)
    except Exception as e:
        print(f"Error creating temporary directory: {e}")
        return
    
    # Read file
    try:
        with open('hex.txt', 'r', encoding='utf-8') as f:
            private_keys = [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        print("Error: hex.txt file not found!")
        cleanup_temp_files(temp_dir)
        return
    except Exception as e:
        print(f"Error reading file: {e}")
        cleanup_temp_files(temp_dir)
        return
    
    total_keys = len(private_keys)
    if total_keys == 0:
        print("hex.txt file is empty!")
        cleanup_temp_files(temp_dir)
        return
    
    print(f"Keys found: {total_keys:,}")
    print(f"Start time: {datetime.now().strftime('%H:%M:%S')}")
    print(f"Temp directory: {temp_dir}")
    print("-" * 60)
    
    # Initialize progress bar
    progress_bar = ProgressBar(total_keys)
    
    # Automatic thread detection (but not more than needed)
    num_threads = min(4, os.cpu_count() or 2)  # Reduce thread count for stability
    print(f"Threads: {num_threads}")
    
    # Split into chunks with memory control
    chunk_size = min(1000, max(100, total_keys // (num_threads * 20)))  # Reduce chunk size
    chunks = []
    for i in range(0, total_keys, chunk_size):
        chunks.append(private_keys[i:i + chunk_size])
    
    start_time = time.time()
    chunk_files = []
    
    try:
        with ThreadPoolExecutor(max_workers=num_threads) as executor:
            # Submit tasks
            future_to_chunk = {}
            for i, chunk in enumerate(chunks):
                future = executor.submit(process_chunk, chunk, i, temp_dir)
                future_to_chunk[future] = i
            
            # Collect results
            for future in as_completed(future_to_chunk):
                try:
                    success_count, error_count, chunk_len, temp_file = future.result()
                    progress_bar.update(chunk_len, error_count)
                    chunk_files.append((future_to_chunk[future], temp_file))
                except Exception as e:
                    print(f"\nError processing chunk: {e}")
        
        # Finish progress bar
        progress_bar.finish()
        
    except KeyboardInterrupt:
        print("\n\nInterrupted by user!")
        print(f"Processed: {progress_bar.processed:,}/{total_keys:,}")
        # Even on interruption, attempt to save processed data
    
    except Exception as e:
        print(f"\nUnexpected error: {e}")
    
    print("-" * 60)
    elapsed_time = time.time() - start_time
    
    # Merge temporary files in correct order
    print("Merging results...")
    try:
        # Sort files by chunk index
        chunk_files.sort(key=lambda x: x[0])
        
        # Collect all addresses (chunk by chunk to avoid memory overload)
        all_addresses = []
        valid_addresses = []
        
        for chunk_idx, temp_file in chunk_files:
            try:
                with open(temp_file, 'r', encoding='utf-8') as f:
                    chunk_addresses = [line.strip() for line in f if line.strip()]
                    all_addresses.extend(chunk_addresses)
                    
                    # Collect valid addresses separately
                    for addr in chunk_addresses:
                        if addr != "ERROR":
                            valid_addresses.append(addr)
            except Exception as e:
                print(f"Error reading temporary file {temp_file}: {e}")
        
        # Save all addresses
        print("Saving all addresses...")
        if safe_write_file('addresses.txt', all_addresses):
            print(f"✓ All addresses saved to addresses.txt")
        else:
            print("✗ Failed to save addresses.txt")
        
        # Save only valid addresses
        if valid_addresses:
            print("Saving valid addresses...")
            if safe_write_file('valid_addresses.txt', valid_addresses):
                print(f"✓ Valid addresses saved to valid_addresses.txt ({len(valid_addresses):,})")
            else:
                print("✗ Failed to save valid_addresses.txt")
        
        # Save statistics
        stats_content = [
            f"Ethereum Private Key Conversion",
            f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"",
            f"GENERAL STATISTICS:",
            f"Total keys: {total_keys:,}",
            f"Successful: {len(valid_addresses):,}",
            f"Errors: {progress_bar.failed:,}",
            f"",
            f"TIME INDICATORS:",
            f"Start: {datetime.fromtimestamp(start_time).strftime('%H:%M:%S')}",
            f"End: {datetime.now().strftime('%H:%M:%S')}",
            f"Total time: {elapsed_time:.1f} seconds",
            f"Average speed: {total_keys/elapsed_time:,.0f} keys/s",
            f"",
            f"SETTINGS:",
            f"Threads: {num_threads}",
            f"Chunk size: {chunk_size}",
        ]
        
        if safe_write_file('conversion_stats.txt', stats_content):
            print(f"✓ Statistics saved to conversion_stats.txt")
        
    except Exception as e:
        print(f"\nCRITICAL ERROR while merging results: {e}")
        print("Attempting to save temporary files...")
        
        # Try to save at least something
        try:
            emergency_dir = f"emergency_results_{int(time.time())}"
            os.makedirs(emergency_dir, exist_ok=True)
            for chunk_idx, temp_file in chunk_files:
                if os.path.exists(temp_file):
                    import shutil
                    shutil.copy(temp_file, os.path.join(emergency_dir, os.path.basename(temp_file)))
            print(f"Temporary files saved to {emergency_dir}")
        except:
            print("Failed to save temporary files!")
    
    finally:
        # Cleanup temporary files
        print("\nCleaning up temporary files...")
        cleanup_temp_files(temp_dir)
    
    print("-" * 60)
    print(f"Finished: {datetime.now().strftime('%H:%M:%S')}")
    print(f"Total time: {elapsed_time:.1f}s")
    print(f"Successful: {len(valid_addresses) if 'valid_addresses' in locals() else 0:,}")
    print(f"Errors: {progress_bar.failed:,}")
    
    # Warning if there were many errors
    if progress_bar.failed > total_keys * 0.1:  # If more than 10% errors
        print("\n⚠ WARNING: Many conversion errors!")
        print("Check the private key format in hex.txt")
    
    print("\nDone!")

if __name__ == "__main__":
    try:
        import eth_account
        main()
    except ImportError:
        print("eth_account library required!")
        print("Install: pip install eth_account")
        input("Press Enter to exit...")