import argparse
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml


def setup_logging(log_file):
    """Configure logging to file and console."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler(sys.stdout)
        ]
    )


def load_config(config_path):
    """Load and validate configuration from YAML file."""
    try:
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)
        
        # Validate required fields
        required_fields = ['seed', 'window', 'version']
        missing_fields = [field for field in required_fields if field not in config]
        
        if missing_fields:
            raise ValueError(f"Missing required config fields: {', '.join(missing_fields)}")
        
        # Validate types
        if not isinstance(config['seed'], int):
            raise ValueError("Config field 'seed' must be an integer")
        if not isinstance(config['window'], int) or config['window'] <= 0:
            raise ValueError("Config field 'window' must be a positive integer")
        if not isinstance(config['version'], str):
            raise ValueError("Config field 'version' must be a string")
        
        logging.info(f"Config loaded successfully: seed={config['seed']}, window={config['window']}, version={config['version']}")
        return config
    
    except FileNotFoundError:
        raise FileNotFoundError(f"Config file not found: {config_path}")
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML format: {e}")


def load_dataset(input_path):
    """Load and validate dataset from CSV file."""
    try:
        # Check if file exists
        if not Path(input_path).exists():
            raise FileNotFoundError(f"Input file not found: {input_path}")
        
        # Load CSV
        df = pd.read_csv(input_path)
        
        # Check if file is empty
        if df.empty:
            raise ValueError("Input file is empty")
        
        # Validate required column
        if 'close' not in df.columns:
            raise ValueError(f"Missing required column 'close'. Available columns: {', '.join(df.columns)}")
        
        # Validate close column has numeric data
        if not pd.api.types.is_numeric_dtype(df['close']):
            raise ValueError("Column 'close' must contain numeric data")
        
        logging.info(f"Dataset loaded successfully: {len(df)} rows")
        return df
    
    except pd.errors.EmptyDataError:
        raise ValueError("Input file is empty or invalid CSV format")
    except pd.errors.ParserError as e:
        raise ValueError(f"Invalid CSV format: {e}")


def compute_rolling_mean(df, window):
    """Compute rolling mean on close prices."""
    logging.info(f"Computing rolling mean with window={window}")
    
    # Compute rolling mean
    # The first (window-1) rows will have NaN values
    df['rolling_mean'] = df['close'].rolling(window=window, min_periods=window).mean()
    
    return df


def generate_signal(df):
    """Generate binary signal based on close vs rolling mean."""
    logging.info("Generating binary signals")
    
    # Generate signal: 1 if close > rolling_mean, else 0
    # For rows with NaN rolling_mean, signal will be NaN and excluded from calculations
    df['signal'] = (df['close'] > df['rolling_mean']).astype(float)
    
    # Replace NaN signals with NaN (they will be excluded from mean calculation)
    df.loc[df['rolling_mean'].isna(), 'signal'] = np.nan
    
    return df


def compute_metrics(df, config, latency_ms):
    """Compute and return metrics."""
    rows_processed = len(df)
    
    # Calculate signal rate excluding NaN values
    signal_rate = df['signal'].mean()
    
    metrics = {
        "version": config['version'],
        "rows_processed": rows_processed,
        "metric": "signal_rate",
        "value": round(signal_rate, 4),
        "latency_ms": latency_ms,
        "seed": config['seed'],
        "status": "success"
    }
    
    logging.info(f"Metrics computed: rows_processed={rows_processed}, signal_rate={signal_rate:.4f}, latency_ms={latency_ms}")
    
    return metrics


def write_metrics(metrics, output_path):
    """Write metrics to JSON file."""
    with open(output_path, 'w') as f:
        json.dump(metrics, f, indent=2)
    logging.info(f"Metrics written to {output_path}")


def write_error_metrics(error_message, output_path, version="v1"):
    """Write error metrics to JSON file."""
    metrics = {
        "version": version,
        "status": "error",
        "error_message": error_message
    }
    with open(output_path, 'w') as f:
        json.dump(metrics, f, indent=2)
    logging.error(f"Error metrics written to {output_path}")


def main():
    parser = argparse.ArgumentParser(description='Process OHLCV data and generate signals')
    parser.add_argument('--input', required=True, help='Input CSV file path')
    parser.add_argument('--config', required=True, help='Config YAML file path')
    parser.add_argument('--output', required=True, help='Output metrics JSON file path')
    parser.add_argument('--log-file', required=True, help='Log file path')
    
    args = parser.parse_args()
    
    # Setup logging
    setup_logging(args.log_file)
    
    logging.info("=" * 60)
    logging.info("Job started")
    logging.info("=" * 60)
    
    start_time = time.time()
    
    try:
        # Load and validate config
        config = load_config(args.config)
        
        # Set random seed
        np.random.seed(config['seed'])
        logging.info(f"Random seed set to {config['seed']}")
        
        # Load and validate dataset
        df = load_dataset(args.input)
        
        # Compute rolling mean
        df = compute_rolling_mean(df, config['window'])
        
        # Generate signal
        df = generate_signal(df)
        
        # Calculate latency
        end_time = time.time()
        latency_ms = int((end_time - start_time) * 1000)
        
        # Compute metrics
        metrics = compute_metrics(df, config, latency_ms)
        
        # Write metrics
        write_metrics(metrics, args.output)
        
        # Print final metrics to stdout
        print(json.dumps(metrics, indent=2))
        
        logging.info("=" * 60)
        logging.info("Job completed successfully")
        logging.info("=" * 60)
        
        sys.exit(0)
    
    except Exception as e:
        error_message = str(e)
        logging.error(f"Job failed: {error_message}", exc_info=True)
        
        # Try to get version from config if possible
        version = "v1"
        try:
            with open(args.config, 'r') as f:
                config = yaml.safe_load(f)
                version = config.get('version', 'v1')
        except:
            pass
        
        # Write error metrics
        write_error_metrics(error_message, args.output, version)
        
        # Print error metrics to stdout
        error_metrics = {
            "version": version,
            "status": "error",
            "error_message": error_message
        }
        print(json.dumps(error_metrics, indent=2))
        
        logging.info("=" * 60)
        logging.info("Job ended with errors")
        logging.info("=" * 60)
        
        sys.exit(1)


if __name__ == "__main__":
    main()
