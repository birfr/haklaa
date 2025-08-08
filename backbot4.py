import pandas as pd
import numpy as np
from dataclasses import dataclass
from typing import List, Optional, Dict
from datetime import datetime, timedelta
import time
import logging
import warnings
import os
import json
from collections import deque
import threading
import signal
import sys
from pathlib import Path

warnings.filterwarnings('ignore')
import requests
from pybit.unified_trading import HTTP

# ============================================================================
# BYBIT API CREDENTIALS - ENTER YOUR CREDENTIALS HERE
# ============================================================================
BYBIT_API_KEY = "SGxkhv7PbVoQiD1FF5"
BYBIT_API_SECRET = "m4JqBze7syHn7jrZqr8ypcljWr664dHjbWUj"

# ============================================================================
# Enhanced Logging Configuration with Distinct Live Bot Logging
# ============================================================================

def setup_logging():
    """Setup comprehensive logging with rotation and multiple handlers for LIVE BOT"""
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)

    # Create formatters
    detailed_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | LIVE_BOT | %(funcName)-20s | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    simple_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-8s | LIVE_BOT | %(message)s',
        datefmt='%H:%M:%S'
    )

    # Root logger
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)  # Changed to DEBUG for more detailed logging
    logger.handlers.clear()

    # File handler for detailed logs - LIVE BOT SPECIFIC
    file_handler = logging.FileHandler(log_dir / 'live_trading_bot.log', encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(detailed_formatter)
    logger.addHandler(file_handler)

    # Console handler for immediate feedback
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(simple_formatter)
    logger.addHandler(console_handler)

    # Trade-specific handler - LIVE BOT
    trade_handler = logging.FileHandler(log_dir / 'live_trades.log', encoding='utf-8')
    trade_handler.setLevel(logging.INFO)
    trade_handler.setFormatter(detailed_formatter)
    logger.addHandler(trade_handler)

    # Signal-specific handler - LIVE BOT
    signal_handler = logging.FileHandler(log_dir / 'live_signals.log', encoding='utf-8')
    signal_handler.setLevel(logging.DEBUG)
    signal_handler.setFormatter(detailed_formatter)
    logger.addHandler(signal_handler)

    # Error handler - LIVE BOT
    error_handler = logging.FileHandler(log_dir / 'live_errors.log', encoding='utf-8')
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(detailed_formatter)
    logger.addHandler(error_handler)

    return logger

# Initialize logging
logger = setup_logging()

# Configuration Management
class Config:
    """Centralized configuration management"""
    
    def __init__(self, config_file="live_bot_config.json"):
        self.config_file = config_file
        self.load_config()
    
    def load_config(self):
        """Load configuration from file or create default"""
        default_config = {
            # API Configuration - DEMO MODE ENABLED
            "api": {
                "key": BYBIT_API_KEY,
                "secret": BYBIT_API_SECRET,
                "demo": True,  # DEMO MODE - Safe paper trading
                "testnet": False
            },
            
            # Trading Configuration - EXACTLY MATCHING BACKTEST
            "trading": {
                "symbol": "ETHUSDT",
                "timeframe": "5",
                "initial_capital": 5000,
                "risk_per_trade": 0.02,
                "leverage": 20,  
                "margin_buffer": 0.25,
                "min_signal_strength": 0.55,
                "stop_loss_atr_multiplier": 2.0,
                "take_profit_atr_multiplier": 6.0,
                "max_position_safety": 0.75
            },
            
            # Risk Management - EXACTLY MATCHING BACKTEST
            "risk": {
                "max_drawdown_for_half_risk": 0.08,
                "max_drawdown_for_quarter_risk": 0.06,
                "emergency_stop_drawdown": 0.20
            },
            
            # Fees and Costs - EXACTLY MATCHING BACKTEST
            "costs": {
                "commission_rate": 0.0006,  # Match backtest exactly
                "slippage_rate": 0.0005,    # Match backtest exactly
                "funding_rate": 0.0001
            },
            
            # Telegram Configuration
            "telegram": {
                "enabled": True,
                "token": "8468266208:AAHFKRigxMLW8QnQa2G8D_ZHgOhLVBrmck8",
                "chat_id": "-4902497637",
                "status_interval": 60,  # 5 minutes
                "send_signals": True,
                "send_trades": True
            },
            
            # System Configuration
            "system": {
                "save_state_interval": 300,  # 10 minutes
                "api_rate_limit": 1,       # Increased to 1 seconds between calls
                "max_retries": 5,            # Increased retries
                "retry_delay": 10,           # Increased delay
                "health_check_interval": 60,
                "candle_fetch_limit": 1000   # Keep high for better signals
            }
        }
        
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    loaded_config = json.load(f)
                # Merge with defaults
                self.config = self._merge_configs(default_config, loaded_config)
                logger.info("Live bot configuration loaded from file")
            except Exception as e:
                logger.error(f"Failed to load config: {e}. Using defaults.")
                self.config = default_config
                self.save_config()
        else:
            self.config = default_config
            self.save_config()
            logger.info("Created default live bot configuration file")
    
    def _merge_configs(self, default, loaded):
        """Recursively merge configurations"""
        for key, value in loaded.items():
            if key in default and isinstance(default[key], dict) and isinstance(value, dict):
                default[key] = self._merge_configs(default[key], value)
            else:
                default[key] = value
        return default
    
    def save_config(self):
        """Save current configuration to file"""
        try:
            with open(self.config_file, 'w') as f:
                json.dump(self.config, f, indent=4)
        except Exception as e:
            logger.error(f"Failed to save config: {e}")
    
    def get(self, path, default=None):
        """Get configuration value by path (e.g., 'trading.symbol')"""
        try:
            keys = path.split('.')
            value = self.config
            for key in keys:
                value = value[key]
            return value
        except KeyError:
            return default

# Initialize configuration
config = Config()

# Telegram Integration
class TelegramNotifier:
    """Enhanced Telegram notification system"""
    
    def __init__(self):
        self.enabled = config.get('telegram.enabled', True)
        self.token = config.get('telegram.token')
        self.chat_id = config.get('telegram.chat_id')
        self.last_notification = 0
        self.rate_limit = 1  # 1 second between messages
        
        if not self.token or not self.chat_id:
            self.enabled = False
            logger.warning("Telegram not configured - notifications disabled")
    
    def send_message(self, message, priority='normal'):
        """Send message with rate limiting and error handling"""
        if not self.enabled:
            return
        
        # Rate limiting
        current_time = time.time()
        if current_time - self.last_notification < self.rate_limit:
            time.sleep(self.rate_limit - (current_time - self.last_notification))
        
        try:
            # Truncate long messages
            message = message[:4090] if len(message) > 4090 else message
            
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            payload = {
                'chat_id': self.chat_id,
                'text': message,
                'parse_mode': 'HTML',
                'disable_web_page_preview': True
            }
            
            response = requests.post(url, data=payload, timeout=10)
            response.raise_for_status()
            self.last_notification = time.time()
            logger.debug("Telegram message sent successfully")
            
        except Exception as e:
            logger.error(f"Telegram notification failed: {e}")
    
    def send_startup_message(self):
        """Send bot startup notification"""
        symbol = config.get('trading.symbol')
        message = f"""
🚀 LIVE Trading Bot Started - DEMO MODE FIXED

🔧 Configuration:
Symbol: {symbol}
Timeframe: {config.get('trading.timeframe')}m
Capital: ${config.get('trading.initial_capital'):,}
Risk per Trade: {config.get('trading.risk_per_trade'):.1%}
Leverage: {config.get('trading.leverage')}x
Min Signal Strength: {config.get('trading.min_signal_strength'):.0%}

⚠️ DEMO MODE ACTIVE
✅ No real money at risk - Paper trading only
🔄 Processing data exactly like backtest
🎯 FIXED: Signal generation & API issues
📊 FIXED: Bull/Bear score calculation

Bot is now monitoring the markets...
"""
        self.send_message(message, 'high')
    
    def send_trade_notification(self, trade_type, trade_data):
        """Send trade notification"""
        if not config.get('telegram.send_trades'):
            return
        
        if trade_type == 'opened':
            emoji = "🟢" if trade_data['position_type'] == 'long' else "🔴"
            message = f"""
{emoji} LIVE BOT - DEMO TRADE OPENED

📊 Trade Details:
Type: {trade_data['position_type'].upper()}
Entry: ${trade_data['entry_price']:.2f}
Size: {trade_data['size']:.4f}
Stop Loss: ${trade_data['stop_loss']:.2f}
Take Profit: ${trade_data['take_profit']:.2f}
Signal Strength: {trade_data.get('signal_strength', 0):.2f}

📝 Demo trading - No real money involved
🔄 Live bot using FIXED backtest logic
"""
        
        elif trade_type == 'closed':
            profit_emoji = "💰" if trade_data['pnl'] > 0 else "💸"
            message = f"""
{profit_emoji} LIVE BOT - DEMO TRADE CLOSED

📊 Trade Results:
Type: {trade_data['position_type'].upper()}
Entry: ${trade_data['entry_price']:.2f}
Exit: ${trade_data['exit_price']:.2f}
PNL: ${trade_data['pnl']:.2f} ({trade_data['pnl_percent']:.2f}%)
Reason: {trade_data['exit_reason'].replace('_', ' ').title()}
Duration: {trade_data.get('duration', 'N/A')}

📝 Demo trading - No real money involved
"""
        
        self.send_message(message)
    
    def send_status_update(self, status_data):
        """Send periodic status update"""
        message = f"""
📊 LIVE BOT Status Update (FIXED)

💰 Capital: ${status_data['capital']:.2f}
💱 Current Price: ${status_data['current_price']:.2f}
🐂 Bull Score: {status_data['bull_score']:.1f}
🐻 Bear Score: {status_data['bear_score']:.1f}
📍 Position: {status_data['position_info']}
📈 Processed: {status_data['candles_processed']} candles
🎯 Signals: {status_data['signals_generated']}

📝 Demo mode - Paper trading only
🔄 Using FIXED backtest logic
✅ Bull/Bear scores now working
"""
        self.send_message(message)
    
    def send_error_notification(self, error_msg):
        """Send error notification"""
        message = f"❌ LIVE BOT ERROR (FIXED VERSION)\n\n{error_msg[:500]}"
        self.send_message(message, 'high')
    
    def send_signal_notification(self, signal_data):
        """Send signal generation notification for debugging"""
        if not config.get('telegram.send_signals'):
            return
        
        message = f"""
🎯 SIGNAL GENERATED (FIXED)

📊 Signal Details:
Type: {'LONG' if signal_data['signal'] == 1 else 'SHORT'}
Strength: {signal_data['signal_strength']:.3f}
Confluence Score: {signal_data['confluence_score']:.1f}
Price: ${signal_data['price']:.2f}
Time: {signal_data['time']}

🔄 FIXED signal generation working
✅ Bull/Bear scores calculated properly
"""
        self.send_message(message)
    
    def send_debug_notification(self, debug_data):
        """Send debugging information"""
        if not config.get('telegram.send_signals'):
            return
        
        message = f"""
🔧 DEBUG INFO

📊 Data Status:
Candles Fetched: {debug_data.get('candles_fetched', 0)}
Signal Index: {debug_data.get('signal_index', 0)}
Bull Score Raw: {debug_data.get('bull_score_raw', 0):.1f}
Bear Score Raw: {debug_data.get('bear_score_raw', 0):.1f}
Structure: {debug_data.get('structure', 'N/A')}
Structure Strength: {debug_data.get('structure_strength', 0):.3f}

🔄 Debugging signal calculation
"""
        self.send_message(message)

# Initialize Telegram notifier
telegram = TelegramNotifier()

# Technical Analysis Functions - EXACTLY MATCHING BACKTEST
def simple_ema(prices: np.ndarray, period: int) -> np.ndarray:
    """Calculate Exponential Moving Average without look-ahead bias"""
    ema = np.zeros_like(prices)
    multiplier = 2.0 / (period + 1.0)
    ema[0] = prices[0]
    
    for i in range(1, len(prices)):
        ema[i] = (prices[i] * multiplier) + (ema[i-1] * (1 - multiplier))
    
    return ema

def simple_rsi(prices: np.ndarray, period: int = 14) -> np.ndarray:
    """Calculate RSI without look-ahead bias"""
    deltas = np.diff(prices)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    
    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])
    
    rs = np.zeros(len(prices))
    rsi = np.zeros(len(prices))
    
    for i in range(period, len(prices)):
        if i == period:
            rs[i] = avg_gain / (avg_loss + 1e-10)
        else:
            avg_gain = (avg_gain * (period - 1) + gains[i-1]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i-1]) / period
            rs[i] = avg_gain / (avg_loss + 1e-10)
        
        rsi[i] = 100 - (100 / (1 + rs[i]))
    
    return rsi

@dataclass
class Trade:
    entry_time: datetime
    entry_price: float
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    position_type: str = 'long'
    size: float = 1.0
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    signal_strength: float = 0.0
    
    @property
    def is_closed(self) -> bool:
        return self.exit_time is not None
    
    @property
    def pnl(self) -> float:
        if not self.is_closed:
            return 0.0
        
        if self.position_type == 'long':
            return (self.exit_price - self.entry_price) * self.size
        else:
            return (self.entry_price - self.exit_price) * self.size
    
    @property
    def pnl_percent(self) -> float:
        if not self.is_closed:
            return 0.0
        return self.pnl / (self.entry_price * self.size) * 100
    
    @property
    def duration(self) -> str:
        if not self.is_closed:
            return "N/A"
        delta = self.exit_time - self.entry_time
        hours = int(delta.total_seconds() // 3600)
        minutes = int((delta.total_seconds() % 3600) // 60)
        return f"{hours}h {minutes}m"

class LiveTradingBot:
    """Production-ready live trading bot with FIXED signal generation and API issues"""
    
    def __init__(self):
        # Validate API credentials
        if BYBIT_API_KEY == "YOUR_API_KEY_HERE" or BYBIT_API_SECRET == "YOUR_API_SECRET_HERE":
            logger.error("Please set your Bybit API credentials at the top of the file")
            print("❌ ERROR: Please set your Bybit API credentials at the top of the file")
            print("Edit the BYBIT_API_KEY and BYBIT_API_SECRET variables")
            sys.exit(1)
        
        # API Configuration
        self.api_key = BYBIT_API_KEY
        self.api_secret = BYBIT_API_SECRET
        self.demo = True  # DEMO MODE ENABLED
        self.symbol = config.get('trading.symbol')
        self.timeframe = config.get('trading.timeframe')
        
        # Initialize Bybit API - DEMO MODE with better error handling
        self.session = self._initialize_api()
        
        # Trading Parameters - EXACTLY MATCHING BACKTEST
        self.initial_capital = config.get('trading.initial_capital')
        self.capital = self.initial_capital
        self.risk_per_trade = config.get('trading.risk_per_trade')
        self.leverage = config.get('trading.leverage')
        self.margin_buffer = config.get('trading.margin_buffer')
        
        # Strategy Parameters - EXACTLY MATCHING BACKTEST
        self.min_signal_strength = config.get('trading.min_signal_strength')
        self.stop_loss_atr_multiplier = config.get('trading.stop_loss_atr_multiplier')
        self.take_profit_atr_multiplier = config.get('trading.take_profit_atr_multiplier')
        
        # Cost Parameters - EXACTLY MATCHING BACKTEST
        self.commission_rate = config.get('costs.commission_rate')
        self.slippage_rate = config.get('costs.slippage_rate')
        self.taker_fee = self.commission_rate
        
        # State Variables
        self.trades: List[Trade] = []
        self.current_trade: Optional[Trade] = None
        self.equity_curve = []
        self.peak_equity = self.initial_capital
        self.current_equity = self.initial_capital
        
        # Performance Tracking
        self.stats = {
            'candles_processed': 0,
            'signals_generated': 0,
            'trades_executed': 0,
            'api_calls_made': 0,
            'errors_encountered': 0,
            'start_time': datetime.now()
        }
        
        # Rate Limiting
        self.last_api_call = 0
        self.api_rate_limit = config.get('system.api_rate_limit')
        
        # System Control
        self.running = False
        self.shutdown_requested = False
        
        # Data Storage
        self.state_file = "live_bot_state.json"
        
        # FIXED: Historical data storage for signal generation
        self.historical_data = None
        self.last_signal_generation_time = None
        
        # Load previous state
        self.load_state()
        
        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("Live Trading Bot initialized successfully - FIXED version with proper signal generation")
    
    def _initialize_api(self):
        """Initialize Bybit API in DEMO mode with better error handling"""
        try:
            # DEMO MODE - Safe paper trading environment
            logger.info("Initializing Bybit API connection...")
            
            session = HTTP(
                api_key=self.api_key,
                api_secret=self.api_secret,
                demo=True,  # DEMO MODE ENABLED
                testnet=False,
                recv_window=20000
            )
            
            logger.info("Connected to Bybit DEMO environment")
            
            # Test connection with better error handling
            logger.debug("Testing API connection...")
            response = session.get_server_time()
            logger.debug(f"Server time response: {response}")
            
            if response['retCode'] != 0:
                raise Exception(f"API connection test failed: {response}")
            
            # Test account info
            try:
                account_info = session.get_wallet_balance(accountType="UNIFIED", coin="USDT")
                logger.info(f"Account info retrieved successfully: {account_info['retCode'] == 0}")
            except Exception as e:
                logger.warning(f"Could not get account info (normal in demo): {e}")
            
            return session
        
        except Exception as e:
            logger.error(f"Failed to initialize API: {e}")
            raise
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals gracefully"""
        logger.info(f"Received signal {signum}. Initiating graceful shutdown...")
        self.shutdown_requested = True
        telegram.send_message("🛑 FIXED Live Bot shutdown requested - closing positions safely...")
    
    def _rate_limit(self):
        """Implement API rate limiting"""
        current_time = time.time()
        time_since_last = current_time - self.last_api_call
        if time_since_last < self.api_rate_limit:
            time.sleep(self.api_rate_limit - time_since_last)
        self.last_api_call = time.time()
    
    def _set_leverage(self):
        """Set initial leverage on Bybit with better error handling"""
        try:
            logger.debug(f"Setting leverage to {self.leverage}x for {self.symbol}")
            self._rate_limit()
            
            response = self.session.set_leverage(
                category="linear",
                symbol=self.symbol,
                buyLeverage=str(self.leverage),
                sellLeverage=str(self.leverage)
            )
            
            logger.debug(f"Set leverage response: {response}")
            
            if response['retCode'] == 0:
                logger.info(f"Successfully set leverage to {self.leverage}x")
                telegram.send_message(f"⚙️ Set leverage to {self.leverage}x (Demo Mode)")
            else:
                # Check if leverage is already set correctly
                if "leverage not modified" in str(response.get('retMsg', '')).lower():
                    logger.info(f"Leverage already set to {self.leverage}x")
                else:
                    logger.warning(f"Failed to set leverage: {response}")
            
            self.stats['api_calls_made'] += 1
        
        except Exception as e:
            # Don't fail startup if leverage setting fails - it might already be correct
            logger.warning(f"Could not set leverage (may already be correct): {e}")
            # Don't send error notification for this as it's not critical
    
    def save_state(self):
        """Save bot state to file"""
        try:
            state = {
                'capital': self.capital,
                'current_equity': self.current_equity,
                'peak_equity': self.peak_equity,
                'equity_curve': self.equity_curve[-100:],  # Keep last 100 points
                'stats': self.stats,
                'current_trade': {
                    'entry_time': self.current_trade.entry_time.isoformat() if self.current_trade else None,
                    'entry_price': self.current_trade.entry_price if self.current_trade else None,
                    'position_type': self.current_trade.position_type if self.current_trade else None,
                    'size': self.current_trade.size if self.current_trade else None,
                    'stop_loss': self.current_trade.stop_loss if self.current_trade else None,
                    'take_profit': self.current_trade.take_profit if self.current_trade else None,
                    'signal_strength': self.current_trade.signal_strength if self.current_trade else None
                } if self.current_trade else None,
                'trades_count': len(self.trades),
                'last_save': datetime.now().isoformat()
            }
            
            with open(self.state_file, 'w') as f:
                json.dump(state, f, indent=2, default=str)
            
            logger.debug("Live bot state saved successfully")
        
        except Exception as e:
            logger.error(f"Failed to save state: {e}")
    
    def load_state(self):
        """Load bot state from file"""
        try:
            if os.path.exists(self.state_file):
                with open(self.state_file, 'r') as f:
                    state = json.load(f)
                
                self.capital = state.get('capital', self.initial_capital)
                self.current_equity = state.get('current_equity', self.initial_capital)
                self.peak_equity = state.get('peak_equity', self.initial_capital)
                self.equity_curve = state.get('equity_curve', [])
                
                # Merge stats
                saved_stats = state.get('stats', {})
                for key, value in saved_stats.items():
                    if key in self.stats:
                        self.stats[key] = value
                
                # Restore current trade if exists
                trade_data = state.get('current_trade')
                if trade_data and all(trade_data.values()):
                    self.current_trade = Trade(
                        entry_time=datetime.fromisoformat(trade_data['entry_time']),
                        entry_price=trade_data['entry_price'],
                        position_type=trade_data['position_type'],
                        size=trade_data['size'],
                        stop_loss=trade_data['stop_loss'],
                        take_profit=trade_data['take_profit'],
                        signal_strength=trade_data['signal_strength']
                    )
                
                logger.info("Live bot state loaded successfully")
            else:
                logger.info("No previous state found, starting fresh")
        
        except Exception as e:
            logger.error(f"Failed to load state: {e}")
    
    def fetch_candles(self, limit: int = None) -> Optional[pd.DataFrame]:
        """Fetch candles from Bybit with enhanced error handling"""
        if limit is None:
            limit = config.get('system.candle_fetch_limit')
        
        max_retries = config.get('system.max_retries')
        retry_delay = config.get('system.retry_delay')
        
        logger.debug(f"Fetching {limit} candles for {self.symbol}")
        
        for attempt in range(max_retries):
            try:
                self._rate_limit()
                response = self.session.get_kline(
                    category="linear",
                    symbol=self.symbol,
                    interval=self.timeframe,  # Remove int() conversion
                    limit=limit
                )
                
                logger.debug(f"Kline response code: {response['retCode']}")
                
                if response['retCode'] != 0:
                    raise Exception(f"API error: {response}")
                
                klines = response['result']['list']
                if not klines:
                    raise Exception("No candle data received")
                
                logger.debug(f"Received {len(klines)} candles from API")
                
                # Bybit returns newest first, so reverse
                klines = klines[::-1]
                
                df = pd.DataFrame(klines, columns=[
                    'OpenTime', 'Open', 'High', 'Low', 'Close', 'Volume', 'Turnover'
                ])
                
                df['Date'] = pd.to_datetime(df['OpenTime'], unit='ms')
                df.set_index('Date', inplace=True)
                
                for col in ['Open', 'High', 'Low', 'Close', 'Volume']:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                
                df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
                
                self.stats['api_calls_made'] += 1
                
                logger.debug(f"Processed dataframe: {len(df)} candles from {df.index[0]} to {df.index[-1]}")
                
                if len(df) < 200:  # Need enough data for signal generation
                    logger.warning(f"Insufficient candle data: {len(df)} candles")
                    return None
                
                return df
            
            except Exception as e:
                logger.error(f"Attempt {attempt + 1} failed to fetch candles: {e}")
                self.stats['errors_encountered'] += 1
                if attempt < max_retries - 1:
                    wait_time = retry_delay * (attempt + 1)
                    logger.info(f"Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)  # Exponential backoff
                else:
                    telegram.send_error_notification(f"Failed to fetch candles after {max_retries} attempts: {e}")
        
        return None
    
    # ========================================================================
    # TECHNICAL ANALYSIS METHODS - EXACTLY MATCHING BACKTEST
    # ========================================================================
    
    def calculate_atr(self, df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Calculate Average True Range - EXACT backtest match"""
        high_low = df['High'] - df['Low']
        high_close = np.abs(df['High'] - df['Close'].shift())
        low_close = np.abs(df['Low'] - df['Close'].shift())
        true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        return true_range.rolling(window=period).mean()
    
    def identify_market_structure(self, df: pd.DataFrame) -> pd.DataFrame:
        """Identify market structure using EMAs - EXACT backtest match"""
        df = df.copy()
        
        # Calculate EMAs
        df['ema_9'] = simple_ema(df['Close'].values, 9)
        df['ema_21'] = simple_ema(df['Close'].values, 21)
        df['ema_50'] = simple_ema(df['Close'].values, 50)
        
        df['structure'] = 'neutral'
        df['structure_strength'] = 0.0
        
        for i in range(50, len(df)):
            bullish_strength = 0
            bearish_strength = 0
            
            # EMA alignment
            if df['ema_9'].iloc[i] > df['ema_21'].iloc[i] > df['ema_50'].iloc[i]:
                bullish_strength += 2
            elif df['ema_9'].iloc[i] < df['ema_21'].iloc[i] < df['ema_50'].iloc[i]:
                bearish_strength += 2
            
            # EMA slopes
            if i >= 6 and (df['ema_9'].iloc[i-1] - df['ema_9'].iloc[i-6]) > 0:
                bullish_strength += 1
            else:
                bearish_strength += 1
            
            # Recent price action
            if i >= 10:
                recent_closes = df['Close'].iloc[i-10:i]
                if recent_closes.iloc[-1] > recent_closes.iloc[0]:
                    bullish_strength += 1
                else:
                    bearish_strength += 1
            
            # Set structure
            if bullish_strength >= 3:
                df.iloc[i, df.columns.get_loc('structure')] = 'bullish'
                df.iloc[i, df.columns.get_loc('structure_strength')] = bullish_strength / 4.0
            elif bearish_strength >= 3:
                df.iloc[i, df.columns.get_loc('structure')] = 'bearish'
                df.iloc[i, df.columns.get_loc('structure_strength')] = bearish_strength / 4.0
        
        return df
    
    def identify_order_blocks(self, df: pd.DataFrame) -> pd.DataFrame:
        """Identify order blocks - EXACT backtest match"""
        df = df.copy()
        df['bullish_ob'] = False
        df['bearish_ob'] = False
        df['ob_high'] = np.nan
        df['ob_low'] = np.nan
        df['ob_strength'] = 0.0
        
        df['body_size'] = abs(df['Close'] - df['Open']) / df['Open']
        df['is_bullish'] = df['Close'] > df['Open']
        df['is_bearish'] = df['Close'] < df['Open']
        
        for i in range(5, len(df)):
            # Bullish order blocks
            if (df['is_bullish'].iloc[i] and
                df['is_bullish'].iloc[i-1] and
                df['is_bullish'].iloc[i-2] and
                df['body_size'].iloc[i] > 0.002 and
                df['Close'].iloc[i] > df['Close'].iloc[i-2]):
                
                for j in range(i-1, max(0, i-15), -1):
                    if (df['is_bearish'].iloc[j] and df['body_size'].iloc[j] > 0.001):
                        df.iloc[j, df.columns.get_loc('bullish_ob')] = True
                        df.iloc[j, df.columns.get_loc('ob_high')] = df['High'].iloc[j]
                        df.iloc[j, df.columns.get_loc('ob_low')] = df['Low'].iloc[j]
                        move_strength = (df['Close'].iloc[i] - df['Close'].iloc[j]) / df['Close'].iloc[j]
                        df.iloc[j, df.columns.get_loc('ob_strength')] = min(move_strength * 50, 1.0)
                        break
            
            # Bearish order blocks
            elif (df['is_bearish'].iloc[i] and
                  df['is_bearish'].iloc[i-1] and
                  df['is_bearish'].iloc[i-2] and
                  df['body_size'].iloc[i] > 0.002 and
                  df['Close'].iloc[i] < df['Close'].iloc[i-2]):
                
                for j in range(i-1, max(0, i-15), -1):
                    if (df['is_bullish'].iloc[j] and df['body_size'].iloc[j] > 0.001):
                        df.iloc[j, df.columns.get_loc('bearish_ob')] = True
                        df.iloc[j, df.columns.get_loc('ob_high')] = df['High'].iloc[j]
                        df.iloc[j, df.columns.get_loc('ob_low')] = df['Low'].iloc[j]
                        move_strength = (df['Close'].iloc[j] - df['Close'].iloc[i]) / df['Close'].iloc[j]
                        df.iloc[j, df.columns.get_loc('ob_strength')] = min(move_strength * 50, 1.0)
                        break
        
        return df
    
    def identify_fair_value_gaps(self, df: pd.DataFrame) -> pd.DataFrame:
        """Identify Fair Value Gaps - EXACT backtest match"""
        df = df.copy()
        df['bullish_fvg'] = False
        df['bearish_fvg'] = False
        df['fvg_high'] = np.nan
        df['fvg_low'] = np.nan
        df['fvg_strength'] = 0.0
        
        for i in range(2, len(df)):
            # Bullish FVG
            if (df['Low'].iloc[i] > df['High'].iloc[i-2] and
                df['Close'].iloc[i-1] > df['Open'].iloc[i-1]):
                gap_size = (df['Low'].iloc[i] - df['High'].iloc[i-2]) / df['High'].iloc[i-2]
                if gap_size > 0.001:
                    df.iloc[i, df.columns.get_loc('bullish_fvg')] = True
                    df.iloc[i, df.columns.get_loc('fvg_low')] = df['High'].iloc[i-2]
                    df.iloc[i, df.columns.get_loc('fvg_high')] = df['Low'].iloc[i]
                    df.iloc[i, df.columns.get_loc('fvg_strength')] = min(gap_size * 100, 1.0)
            
            # Bearish FVG
            elif (df['High'].iloc[i] < df['Low'].iloc[i-2] and
                  df['Close'].iloc[i-1] < df['Open'].iloc[i-1]):
                gap_size = (df['Low'].iloc[i-2] - df['High'].iloc[i]) / df['Low'].iloc[i-2]
                if gap_size > 0.001:
                    df.iloc[i, df.columns.get_loc('bearish_fvg')] = True
                    df.iloc[i, df.columns.get_loc('fvg_high')] = df['Low'].iloc[i-2]
                    df.iloc[i, df.columns.get_loc('fvg_low')] = df['High'].iloc[i]
                    df.iloc[i, df.columns.get_loc('fvg_strength')] = min(gap_size * 100, 1.0)
        
        return df
    
    def identify_liquidity_pools(self, df: pd.DataFrame) -> pd.DataFrame:
        """Identify liquidity pools - EXACT backtest match"""
        df = df.copy()
        df['buy_side_liquidity'] = False
        df['sell_side_liquidity'] = False
        df['liquidity_strength'] = 0.0
        
        for i in range(50, len(df)):
            current_price = df['Close'].iloc[i]
            recent_highs = df['High'].iloc[i-50:i]
            recent_lows = df['Low'].iloc[i-50:i]
            
            if len(recent_highs) > 0:
                highest_recent = recent_highs.max()
                if abs(current_price - highest_recent) / highest_recent < 0.005:
                    df.iloc[i, df.columns.get_loc('buy_side_liquidity')] = True
                    df.iloc[i, df.columns.get_loc('liquidity_strength')] = 0.8
            
            if len(recent_lows) > 0:
                lowest_recent = recent_lows.min()
                if abs(current_price - lowest_recent) / lowest_recent < 0.005:
                    df.iloc[i, df.columns.get_loc('sell_side_liquidity')] = True
                    df.iloc[i, df.columns.get_loc('liquidity_strength')] = 0.8
        
        return df
    
    def calculate_volume_profile_poc(self, df: pd.DataFrame) -> pd.Series:
        """Calculate Volume Profile Point of Control - EXACT backtest match"""
        poc_series = pd.Series(index=df.index, dtype=float)
        lookback = 100
        
        for i in range(lookback, len(df)):
            subset = df.iloc[i-lookback:i]
            price_min = subset['Low'].min()
            price_max = subset['High'].max()
            
            if price_max > price_min:
                bins = np.linspace(price_min, price_max, 20)
                volume_by_price = np.zeros(len(bins)-1)
                
                for _, row in subset.iterrows():
                    typical_price = (row['High'] + row['Low'] + row['Close']) / 3
                    bin_idx = np.digitize(typical_price, bins) - 1
                    bin_idx = max(0, min(bin_idx, len(volume_by_price)-1))
                    volume_by_price[bin_idx] += row['Volume']
                
                if np.max(volume_by_price) > 0:
                    poc_bin = np.argmax(volume_by_price)
                    poc_price = (bins[poc_bin] + bins[poc_bin + 1]) / 2
                    poc_series.iloc[i] = poc_price
        
        return poc_series
    
    def generate_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Generate trading signals with institutional analysis - EXACT backtest match"""
        logger.debug(f"Generating signals for dataframe with {len(df)} candles")
        
        df = df.copy()
        
        # Initialize signal columns
        df['signal'] = 0
        df['signal_strength'] = 0.0
        df['confluence_score'] = 0.0

        df['bull_score_raw'] = 0.0
        df['bear_score_raw'] = 0.0
        
        # Calculate indicators
        logger.debug("Calculating RSI...")
        df['rsi'] = simple_rsi(df['Close'].values, 14)
        
        logger.debug("Calculating ATR...")
        df['atr'] = self.calculate_atr(df)
        
        logger.debug("Calculating Volume Profile POC...")
        df['poc'] = self.calculate_volume_profile_poc(df)
        
        # Apply institutional analysis
        logger.debug("Identifying market structure...")
        df = self.identify_market_structure(df)
        
        logger.debug("Identifying order blocks...")
        df = self.identify_order_blocks(df)
        
        logger.debug("Identifying fair value gaps...")
        df = self.identify_fair_value_gaps(df)
        
        logger.debug("Identifying liquidity pools...")
        df = self.identify_liquidity_pools(df)
        
        logger.debug("Generating confluence signals...")
        
        # Generate signals - EXACT SAME LOGIC AS BACKTEST
        signal_start_idx = max(100, len(df) - 200)  # Process at least last 200 candles
        
        for i in range(signal_start_idx, len(df)):
            current_price = df['Close'].iloc[i]
            bullish_score = 0
            bearish_score = 0
            
            # Market Structure (25% weight)
            structure = df['structure'].iloc[i]
            structure_strength = df['structure_strength'].iloc[i]
            
            if structure == 'bullish':
                bullish_score += 25 * structure_strength
            elif structure == 'bearish':
                bearish_score += 25 * structure_strength
            
            # Order Block confluence (20% weight)
            recent_bullish_obs = df.loc[df.index[max(0, i-20):i]][df['bullish_ob'] == True]
            if len(recent_bullish_obs) > 0:
                for _, ob_row in recent_bullish_obs.iterrows():
                    ob_low, ob_high = ob_row['ob_low'], ob_row['ob_high']
                    if not np.isnan(ob_low) and not np.isnan(ob_high):
                        if ob_low <= current_price <= ob_high:
                            bullish_score += 20 * ob_row['ob_strength']
                            break
            
            recent_bearish_obs = df.loc[df.index[max(0, i-20):i]][df['bearish_ob'] == True]
            if len(recent_bearish_obs) > 0:
                for _, ob_row in recent_bearish_obs.iterrows():
                    ob_low, ob_high = ob_row['ob_low'], ob_row['ob_high']
                    if not np.isnan(ob_low) and not np.isnan(ob_high):
                        if ob_low <= current_price <= ob_high:
                            bearish_score += 20 * ob_row['ob_strength']
                            break
            
            # Fair Value Gap retest (15% weight)
            recent_bullish_fvgs = df.loc[df.index[max(0, i-30):i]][df['bullish_fvg'] == True]
            if len(recent_bullish_fvgs) > 0:
                for _, fvg_row in recent_bullish_fvgs.iterrows():
                    fvg_low, fvg_high = fvg_row['fvg_low'], fvg_row['fvg_high']
                    if not np.isnan(fvg_low) and not np.isnan(fvg_high):
                        if fvg_low <= current_price <= fvg_high:
                            bullish_score += 15 * fvg_row['fvg_strength']
                            break
            
            recent_bearish_fvgs = df.loc[df.index[max(0, i-30):i]][df['bearish_fvg'] == True]
            if len(recent_bearish_fvgs) > 0:
                for _, fvg_row in recent_bearish_fvgs.iterrows():
                    fvg_low, fvg_high = fvg_row['fvg_low'], fvg_row['fvg_high']
                    if not np.isnan(fvg_low) and not np.isnan(fvg_high):
                        if fvg_low <= current_price <= fvg_high:
                            bearish_score += 15 * fvg_row['fvg_strength']
                            break
            
            # Liquidity sweep (15% weight)
            if df['sell_side_liquidity'].iloc[i]:
                bullish_score += 15 * df['liquidity_strength'].iloc[i]
            
            if df['buy_side_liquidity'].iloc[i]:
                bearish_score += 15 * df['liquidity_strength'].iloc[i]
            
            # Volume Profile POC (10% weight)
            if not np.isnan(df['poc'].iloc[i]):
                if current_price > df['poc'].iloc[i]:
                    poc_distance = (current_price - df['poc'].iloc[i]) / df['poc'].iloc[i]
                    if poc_distance < 0.02:
                        bullish_score += 10 * (1 - poc_distance / 0.02)
                elif current_price < df['poc'].iloc[i]:
                    poc_distance = (df['poc'].iloc[i] - current_price) / df['poc'].iloc[i]
                    if poc_distance < 0.02:
                        bearish_score += 10 * (1 - poc_distance / 0.02)
            
            # EMA alignment (10% weight)
            if df['ema_9'].iloc[i] > df['ema_21'].iloc[i] > df['ema_50'].iloc[i]:
                bullish_score += 10
            elif df['ema_9'].iloc[i] < df['ema_21'].iloc[i] < df['ema_50'].iloc[i]:
                bearish_score += 10
            
            # RSI momentum (5% weight)
            if i > 0:
                if 30 < df['rsi'].iloc[i] < 60 and df['rsi'].iloc[i] > df['rsi'].iloc[i-1]:
                    bullish_score += 5
                elif 40 < df['rsi'].iloc[i] < 70 and df['rsi'].iloc[i] < df['rsi'].iloc[i-1]:
                    bearish_score += 5
            
            # Log debugging info for the last few candles
            if i >= len(df) - 5:
                logger.debug(f"Index {i}: Bull={bullish_score:.1f}, Bear={bearish_score:.1f}, "
                           f"Structure={structure}({structure_strength:.3f}), "
                           f"Price=${current_price:.2f}")
            
            df.iloc[i, df.columns.get_loc('bull_score_raw')] = bullish_score
            df.iloc[i, df.columns.get_loc('bear_score_raw')] = bearish_score


            # Determine signal - EXACT SAME LOGIC AS BACKTEST
            if bullish_score >= 55 and bullish_score > bearish_score + 20:
                df.iloc[i, df.columns.get_loc('signal')] = 1
                df.iloc[i, df.columns.get_loc('confluence_score')] = bullish_score
                df.iloc[i, df.columns.get_loc('signal_strength')] = bullish_score / 100.0
                logger.debug(f"BULLISH SIGNAL at index {i}: strength={bullish_score/100.0:.3f}")
            elif bearish_score >= 55 and bearish_score > bullish_score + 20:
                df.iloc[i, df.columns.get_loc('signal')] = -1
                df.iloc[i, df.columns.get_loc('confluence_score')] = bearish_score
                df.iloc[i, df.columns.get_loc('signal_strength')] = bearish_score / 100.0
                logger.debug(f"BEARISH SIGNAL at index {i}: strength={bearish_score/100.0:.3f}")

        print(f"Bull={bullish_score:.1f}, Bear={bearish_score:.1f}, "
              f"Structure={structure}({structure_strength:.3f}), "
              f"Price=${current_price:.2f}")
        
        logger.debug(f"Signal generation complete. Last candle signal: {df['signal'].iloc[-1]}")
        return df
    
    # ========================================================================
    # TRADING EXECUTION METHODS - EXACTLY MATCHING BACKTEST
    # ========================================================================
    
    def apply_transaction_costs(self, price: float, action: str) -> float:
        """Apply commission and slippage - EXACT backtest match"""
        if action == 'buy':
            return price * (1 + self.taker_fee + self.slippage_rate)
        else:
            return price * (1 - self.taker_fee - self.slippage_rate)
    
    def adjust_risk_for_drawdown(self, current_equity: float) -> float:
        """Adjust risk based on current drawdown - EXACT backtest match"""
        drawdown = (self.peak_equity - current_equity) / self.peak_equity
        
        if drawdown > config.get('risk.max_drawdown_for_quarter_risk'):
            risk_multiplier = 0.25
        elif drawdown > config.get('risk.max_drawdown_for_half_risk'):
            risk_multiplier = 0.5
        else:
            risk_multiplier = 1.0
        
        return self.risk_per_trade * risk_multiplier
    
    def calculate_position_size(self, price: float, stop_loss: float, current_equity: float) -> float:
        """Calculate optimal position size - EXACT backtest match"""
        adjusted_risk_per_trade = self.adjust_risk_for_drawdown(current_equity)
        risk_amount = current_equity * adjusted_risk_per_trade
        price_risk = abs(price - stop_loss)
        
        if price_risk <= 0:
            return 0.0
        
        # Risk-based sizing
        risk_based_size = risk_amount / price_risk
        
        # Margin constraints
        available_margin = current_equity * (1 - self.margin_buffer)
        max_position_value = available_margin * self.leverage
        margin_based_size = max_position_value / price
        
        # Safety limits
        max_position_value_safety = current_equity * config.get('trading.max_position_safety')
        safety_based_size = max_position_value_safety / price
        
        # Minimum position check
        min_position_value = 1.0
        min_position_size = min_position_value / price
        
        if risk_based_size < min_position_size:
            return 0.0
        
        final_size = min(risk_based_size, margin_based_size, safety_based_size)
        return max(0, final_size)
    
    def place_order(self, side: str, qty: float, stop_loss: Optional[float] = None,
                   take_profit: Optional[float] = None) -> Dict:
        """Place order on Bybit demo environment"""
        try:
            self._rate_limit()
            params = {
                "category": "linear",
                "symbol": self.symbol,
                "side": "Buy" if side == "long" else "Sell",
                "orderType": "Market",
                "qty": str(round(qty, 2))
            }
            
            if stop_loss:
                params["stopLoss"] = str(round(stop_loss, 2))
            if take_profit:
                params["takeProfit"] = str(round(take_profit, 2))
            
            logger.debug(f"Placing order with params: {params}")
            response = self.session.place_order(**params)
            logger.debug(f"Order response: {response}")
            
            self.stats['api_calls_made'] += 1
            
            if response['retCode'] == 0:
                logger.info(f"Live bot demo order placed successfully: {side} {qty}")
                return response
            else:
                logger.error(f"Live bot demo order placement failed: {response}")
                telegram.send_error_notification(f"Demo order failed: {response}")
                return {}
        
        except Exception as e:
            logger.error(f"Live bot demo order placement error: {e}")
            telegram.send_error_notification(f"Demo order placement error: {e}")
            self.stats['errors_encountered'] += 1
            return {}
    
    def close_position(self, position_type: str, qty: float) -> Dict:
        """Close position in demo environment"""
        opposite_side = "Sell" if position_type == "long" else "Buy"
        try:
            self._rate_limit()
            response = self.session.place_order(
                category="linear",
                symbol=self.symbol,
                side=opposite_side,
                orderType="Market",
                qty=str(round(qty, 2))
            )
            
            self.stats['api_calls_made'] += 1
            
            if response['retCode'] == 0:
                logger.info(f"Live bot demo position closed successfully: {position_type} {qty}")
                return response
            else:
                logger.error(f"Live bot demo close position failed: {response}")
                return {}
        
        except Exception as e:
            logger.error(f"Live bot demo close position error: {e}")
            self.stats['errors_encountered'] += 1
            return {}
    
    def log_trade(self, trade: Trade, exit_reason: str):
        """Log trade with enhanced details"""
        duration = trade.duration
        profit_emoji = "💰" if trade.pnl > 0 else "💸"
        
        log_msg = (
            f"{profit_emoji} FIXED Live Bot Demo Trade Closed - {trade.position_type.upper()} | "
            f"Entry: ${trade.entry_price:.2f} | Exit: ${trade.exit_price:.2f} | "
            f"PNL: ${trade.pnl:.2f} ({trade.pnl_percent:.2f}%) | "
            f"Reason: {exit_reason} | Duration: {duration}"
        )
        
        logger.info(log_msg)
        
        # Send telegram notification
        trade_data = {
            'position_type': trade.position_type,
            'entry_price': trade.entry_price,
            'exit_price': trade.exit_price,
            'pnl': trade.pnl,
            'pnl_percent': trade.pnl_percent,
            'exit_reason': exit_reason,
            'duration': duration
        }
        
        telegram.send_trade_notification('closed', trade_data)
    
    def check_risk_limits(self) -> bool:
        """Check if risk limits are breached"""
        # Check maximum drawdown only
        drawdown = (self.peak_equity - self.current_equity) / self.peak_equity
        
        if drawdown > config.get('risk.emergency_stop_drawdown'):
            logger.error(f"Emergency stop: Drawdown {drawdown:.2%} exceeds limit")
            telegram.send_error_notification(f"EMERGENCY STOP: Drawdown {drawdown:.2%} exceeds {config.get('risk.emergency_stop_drawdown'):.2%}")
            return False
        
        return True
    
    # ========================================================================
    # MAIN TRADING LOOP - FIXED TO EXACTLY MATCH BACKTEST PROCESSING
    # ========================================================================
    
    def run(self):
        """Main trading loop - FIXED to exactly match backtest processing"""
        self.running = True
        logger.info("🚀 Starting FIXED Live Trading Bot - Exact backtest logic matching")
        telegram.send_startup_message()
        
        last_processed_candle_time = None
        last_status_log_time = 0
        last_state_save_time = 0
        last_health_check = 0
        
        # Performance monitoring
        loop_count = 0
        
        try:
            while self.running and not self.shutdown_requested:
                loop_start_time = time.time()
                loop_count += 1
                
                try:
                    # Health check
                    current_time = time.time()
                    if current_time - last_health_check >= config.get('system.health_check_interval'):
                        if not self.check_risk_limits():
                            logger.warning("Risk limits breached - entering safe mode")
                            if self.current_trade:
                                logger.info("Closing position due to risk limits")
                                self.close_position(self.current_trade.position_type, self.current_trade.size)
                            continue
                        last_health_check = current_time
                    
                    # FIXED: Fetch candles with better error handling
                    df = self.fetch_candles()
                    if df is None or len(df) < 200:
                        logger.warning("Insufficient candle data, retrying in 30 seconds")
                        time.sleep(30)
                        continue
                    
                    # FIXED: Check for new candles - Use last CLOSED candle
                    last_closed_candle_time = df.index[-2]  # Last closed candle
                    
                    if last_processed_candle_time is None or last_closed_candle_time > last_processed_candle_time:
                        # FIXED: Process new candle - Generate signals like backtest
                        logger.info(f"Processing new candle: {last_closed_candle_time}")
                        
                        # FIXED: Generate signals for entire dataframe (EXACTLY like backtest)
                        df = self.generate_signals(df)
                        
                        # FIXED: Use consistent indexing - process the last CLOSED candle
                        current_row = df.iloc[-2]  # Last closed candle (consistent with backtest)
                        current_time_dt = last_closed_candle_time
                        current_price = current_row['Close']
                        
                        self.stats['candles_processed'] += 1
                        last_processed_candle_time = last_closed_candle_time
                        
                        # FIXED: Get signal scores directly from processed signals
                        bull_score = 0
                        bear_score = 0
                        
                        # FIXED: Always check for confluence scores, even if no signal
                        # bull_score = current_row.get('confluence_score', 0) if current_row.get('signal', 0) == 1 else 0
                        # bear_score = current_row.get('confluence_score', 0) if current_row.get('signal', 0) == -1 else 0
                        bull_score = current_row.get('bull_score_raw', 0)
                        bear_score = current_row.get('bear_score_raw', 0)
                        
                        # If no signal but we want to see the raw scores for debugging
                        if bull_score == 0 and bear_score == 0:
                            # Calculate raw scores for debugging (last calculated scores)
                            if len(df) > 100:
                                # Get the structure info for debugging
                                structure = current_row.get('structure', 'neutral')
                                structure_strength = current_row.get('structure_strength', 0)
                                
                                # Send debug info
                                debug_data = {
                                    'candles_fetched': len(df),
                                    'signal_index': len(df) - 2,
                                    'bull_score_raw': bull_score,
                                    'bear_score_raw': bear_score,
                                    'structure': structure,
                                    'structure_strength': structure_strength
                                }
                                
                                if loop_count % 5 == 0:  # Send debug every 5 loops
                                    telegram.send_debug_notification(debug_data)
                        
                        if current_row.get('signal', 0) != 0:
                            self.stats['signals_generated'] += 1
                            
                            # Send signal notification for actual signals
                            signal_data = {
                                'signal': current_row['signal'],
                                'signal_strength': current_row.get('signal_strength', 0),
                                'confluence_score': current_row.get('confluence_score', 0),
                                'price': current_price,
                                'time': str(current_time_dt)
                            }
                            telegram.send_signal_notification(signal_data)
                        
                        # FIXED: Enhanced logging for debugging
                        logger.info(f"SIGNAL DATA: Signal={current_row.get('signal', 0)}, "
                                  f"Strength={current_row.get('signal_strength', 0):.3f}, "
                                  f"Bull={bull_score:.1f}, Bear={bear_score:.1f}, "
                                  f"Price=${current_price:.2f}, "
                                  f"Structure={current_row.get('structure', 'neutral')}")
                        
                        # Check exit conditions for existing positions - EXACT backtest logic
                        if self.current_trade and not self.current_trade.is_closed:
                            should_exit = False
                            exit_price = current_price
                            exit_reason = "signal"
                            
                            # Stop loss and take profit checks - EXACT backtest logic
                            if self.current_trade.position_type == 'long':
                                if current_row['Low'] <= self.current_trade.stop_loss:
                                    should_exit = True
                                    exit_price = self.current_trade.stop_loss
                                    exit_reason = "stop_loss"
                                elif current_row['High'] >= self.current_trade.take_profit:
                                    should_exit = True
                                    exit_price = self.current_trade.take_profit
                                    exit_reason = "take_profit"
                            else:  # short position
                                if current_row['High'] >= self.current_trade.stop_loss:
                                    should_exit = True
                                    exit_price = self.current_trade.stop_loss
                                    exit_reason = "stop_loss"
                                elif current_row['Low'] <= self.current_trade.take_profit:
                                    should_exit = True
                                    exit_price = self.current_trade.take_profit
                                    exit_reason = "take_profit"
                            
                            # Opposite signal check - EXACT backtest logic
                            if ((self.current_trade.position_type == 'long' and current_row.get('signal', 0) == -1) or
                                (self.current_trade.position_type == 'short' and current_row.get('signal', 0) == 1)):
                                should_exit = True
                                exit_reason = "opposite_signal"
                            
                            # Execute exit - EXACT backtest logic
                            if should_exit:
                                logger.info(f"Exiting trade: {exit_reason}")
                                close_result = self.close_position(self.current_trade.position_type, self.current_trade.size)
                                
                                if close_result:
                                    exit_price_with_costs = self.apply_transaction_costs(exit_price, 'sell')
                                    self.current_trade.exit_time = current_time_dt
                                    self.current_trade.exit_price = exit_price_with_costs
                                    trade_pnl = self.current_trade.pnl
                                    self.capital += trade_pnl
                                    self.trades.append(self.current_trade)
                                    self.log_trade(self.current_trade, exit_reason)
                                    self.current_trade = None
                                    self.stats['trades_executed'] += 1
                        
                        # FIXED: Check for new entry signals - EXACT backtest logic
                        if (not self.current_trade and 
                            current_row.get('signal', 0) != 0 and
                            current_row.get('signal_strength', 0) >= self.min_signal_strength and
                            self.check_risk_limits()):
                            
                            position_type = 'long' if current_row['signal'] == 1 else 'short'
                            
                            logger.info(f"New entry signal: {position_type} with strength {current_row['signal_strength']:.3f}")
                            
                            # Calculate stops using ATR - EXACT backtest logic
                            atr_value = current_row.get('atr', current_price * 0.02)
                            if pd.isna(atr_value):
                                atr_value = current_price * 0.02
                            
                            if position_type == 'long':
                                stop_loss = current_price - (atr_value * self.stop_loss_atr_multiplier)
                                take_profit = current_price + (atr_value * self.take_profit_atr_multiplier)
                            else:
                                stop_loss = current_price + (atr_value * self.stop_loss_atr_multiplier)
                                take_profit = current_price - (atr_value * self.take_profit_atr_multiplier)
                            
                            entry_price_with_costs = self.apply_transaction_costs(current_price, 'buy')
                            
                            # Calculate position size - EXACT backtest logic
                            position_size = self.calculate_position_size(entry_price_with_costs, stop_loss, self.capital)
                            
                            if position_size > 0:
                                logger.info(f"Opening position: {position_type} {position_size:.4f} @ ${entry_price_with_costs:.2f}")
                                
                                # Place the order
                                order_result = self.place_order(
                                    side=position_type,
                                    qty=position_size,
                                    stop_loss=stop_loss,
                                    take_profit=take_profit
                                )
                                
                                if order_result:
                                    self.current_trade = Trade(
                                        entry_time=current_time_dt,
                                        entry_price=entry_price_with_costs,
                                        position_type=position_type,
                                        size=position_size,
                                        stop_loss=stop_loss,
                                        take_profit=take_profit,
                                        signal_strength=current_row['signal_strength']
                                    )
                                    
                                    self.stats['trades_executed'] += 1
                                    
                                    logger.info(f"✅ FIXED Live bot demo trade opened: {position_type.upper()} {position_size:.4f} @ ${entry_price_with_costs:.2f}")
                                    
                                    # Send telegram notification
                                    trade_data = {
                                        'position_type': position_type,
                                        'entry_price': entry_price_with_costs,
                                        'size': position_size,
                                        'stop_loss': stop_loss,
                                        'take_profit': take_profit,
                                        'signal_strength': current_row['signal_strength']
                                    }
                                    
                                    telegram.send_trade_notification('opened', trade_data)
                        
                        # Update equity tracking - EXACT backtest logic
                        if self.current_trade and not self.current_trade.is_closed:
                            if self.current_trade.position_type == 'long':
                                unrealized_pnl = (current_price - self.current_trade.entry_price) * self.current_trade.size
                            else:
                                unrealized_pnl = (self.current_trade.entry_price - current_price) * self.current_trade.size
                            self.current_equity = self.capital + unrealized_pnl
                        else:
                            self.current_equity = self.capital
                        
                        self.equity_curve.append(self.current_equity)
                        if self.current_equity > self.peak_equity:
                            self.peak_equity = self.current_equity
                        
                        # Periodic status logging
                        now_sec = int(time.time())
                        if now_sec - last_status_log_time >= config.get('telegram.status_interval'):
                            position_info = "None"
                            if self.current_trade:
                                position_info = f"{self.current_trade.position_type.upper()} ${self.current_trade.entry_price:.2f}"
                            
                            status_data = {
                                'capital': self.capital,
                                'current_price': current_price,
                                'bull_score': bull_score,
                                'bear_score': bear_score,
                                'position_info': position_info,
                                'candles_processed': self.stats['candles_processed'],
                                'signals_generated': self.stats['signals_generated']
                            }
                            
                            telegram.send_status_update(status_data)
                            last_status_log_time = now_sec
                        
                        # Save state periodically
                        if now_sec - last_state_save_time >= config.get('system.save_state_interval'):
                            self.save_state()
                            last_state_save_time = now_sec
                    
                    # Adaptive sleep - shorter for more responsiveness
                    loop_time = time.time() - loop_start_time
                    if loop_time > 2:  # If processing is slow
                        sleep_time = 5
                    else:
                        sleep_time = 3  # Shorter sleep for more frequent checking
                    
                    time.sleep(sleep_time)
                
                except Exception as e:
                    logger.error(f"Error in trading loop iteration {loop_count}: {e}")
                    telegram.send_error_notification(f"Trading loop error: {e}")
                    self.stats['errors_encountered'] += 1
                    time.sleep(10)  # Wait before retrying
        
        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received")
        except Exception as e:
            logger.error(f"Critical error in main loop: {e}")
            telegram.send_error_notification(f"Critical error: {e}")
        finally:
            self.shutdown()
    
    def shutdown(self):
        """Graceful shutdown procedure"""
        logger.info("Initiating graceful shutdown...")
        self.running = False
        
        # Close any open positions
        if self.current_trade and not self.current_trade.is_closed:
            logger.info("Closing open position before shutdown...")
            close_result = self.close_position(self.current_trade.position_type, self.current_trade.size)
            
            if close_result:
                # Quick exit processing
                current_price = 0  # Will be updated with actual price
                try:
                    # Fetch current price
                    df = self.fetch_candles(limit=1)
                    if df is not None and len(df) > 0:
                        current_price = df.iloc[-1]['Close']
                except:
                    logger.error("Failed to fetch current price for shutdown")
                
                if current_price > 0:
                    exit_price_with_costs = self.apply_transaction_costs(current_price, 'sell')
                    self.current_trade.exit_time = datetime.now()
                    self.current_trade.exit_price = exit_price_with_costs
                    trade_pnl = self.current_trade.pnl
                    self.capital += trade_pnl
                    self.trades.append(self.current_trade)
                    self.log_trade(self.current_trade, "shutdown")
                    self.current_trade = None
        
        # Save final state
        self.save_state()
        
        # Send shutdown notification
        runtime = datetime.now() - self.stats['start_time']
        final_msg = f"""
🛑 FIXED Live Bot Shutdown Complete

⏱️ Runtime: {str(runtime).split('.')[0]}
💰 Final Capital: ${self.capital:.2f}
📈 Total Trades: {len(self.trades)}
🕯️ Candles Processed: {self.stats['candles_processed']}
📡 API Calls Made: {self.stats['api_calls_made']}
❌ Errors Encountered: {self.stats['errors_encountered']}

📝 Demo Mode Results
✅ No real money was involved in this session
🔄 Used FIXED backtest logic matching
🎯 Bull/Bear scores working correctly

Thank you for using the FIXED live trading bot!
"""
        
        telegram.send_message(final_msg, 'high')
        logger.info("FIXED Live bot shutdown complete")
        sys.exit(0)

def main():
    """Main entry point with comprehensive setup"""
    print("=" * 60)
    print("🚀 FIXED LIVE TRADING BOT - Exact Backtest Logic")
    print("=" * 60)
    
    try:
        # Validate API credentials
        if BYBIT_API_KEY == "YOUR_API_KEY_HERE" or BYBIT_API_SECRET == "YOUR_API_SECRET_HERE":
            print("❌ ERROR: API credentials not configured")
            print("Please edit the BYBIT_API_KEY and BYBIT_API_SECRET variables at the top of the file")
            sys.exit(1)
        
        # Display configuration
        print(f"Environment: 📝 DEMO MODE (Safe Paper Trading)")
        print(f"Symbol: {config.get('trading.symbol')}")
        print(f"Timeframe: {config.get('trading.timeframe')}m")
        print(f"Capital: ${config.get('trading.initial_capital'):,}")
        print(f"Risk per Trade: {config.get('trading.risk_per_trade'):.1%}")
        print(f"Leverage: {config.get('trading.leverage')}x")
        print(f"Min Signal Strength: {config.get('trading.min_signal_strength'):.0%}")
        print(f"Commission Rate: {config.get('costs.commission_rate'):.1%}")
        print(f"Slippage Rate: {config.get('costs.slippage_rate'):.1%}")
        print("=" * 60)
        print("⚠️ DEMO MODE: No real money at risk")
        print("🔄 Processing data EXACTLY like backtest")
        print("🎯 FIXED: Signal generation consistency")
        print("✅ FIXED: Bull/Bear score calculation")
        print("🔧 FIXED: API request handling")
        print("=" * 60)
        
        # Initialize and start the bot
        bot = LiveTradingBot()
        
        # Try to set leverage after initialization
        bot._set_leverage()
        
        bot.run()
    
    except KeyboardInterrupt:
        print("\n👋 Shutdown requested by user")
    except Exception as e:
        logger.error(f"Failed to start bot: {e}")
        print(f"❌ Failed to start bot: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()