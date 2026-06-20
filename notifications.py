import requests
import json
import os
import logging

logger = logging.getLogger(__name__)

def send_telegram_message(message, bot_token=None, chat_id=None):
    """
    Send a text message to Telegram
    
    Args:
        message: Message text to send
        bot_token: Telegram bot token
        chat_id: Telegram chat ID to send message to
        
    Returns:
        True if successful, False otherwise
    """
    if not bot_token:
        bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not chat_id:
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        
    if not bot_token or not chat_id:
        logger.warning("Telegram bot token or chat ID not provided")
        return False
    
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    data = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "Markdown"
    }
    
    try:
        response = requests.post(url, data=data)
        result = response.json()
        
        if response.status_code == 200 and result.get("ok"):
            logger.info("Message sent to Telegram successfully")
            return True
        else:
            logger.error(f"Failed to send message: {result}")
            return False
            
    except Exception as e:
        logger.error(f"Error sending Telegram message: {e}")
        return False


def send_telegram_document(file_path, caption=None, bot_token=None, chat_id=None):
    """
    Send a document to Telegram
    
    Args:
        file_path: Path to the file to send
        caption: Optional caption for the document
        bot_token: Telegram bot token
        chat_id: Telegram chat ID to send message to
        
    Returns:
        True if successful, False otherwise
    """
    if not bot_token:
        bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not chat_id:
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        
    if not bot_token or not chat_id:
        logger.warning("Telegram bot token or chat ID not provided")
        return False
        
    url = f"https://api.telegram.org/bot{bot_token}/sendDocument"
    
    data = {
        "chat_id": chat_id
    }
    
    if caption:
        data["caption"] = caption
    
    try:
        with open(file_path, "rb") as file:
            files = {"document": file}
            response = requests.post(url, data=data, files=files)
            
        result = response.json()
        
        if response.status_code == 200 and result.get("ok"):
            logger.info(f"Document {file_path} sent to Telegram successfully")
            return True
        else:
            logger.error(f"Failed to send document: {result}")
            return False
            
    except Exception as e:
        logger.error(f"Error sending Telegram document: {e}")
        return False


def send_portfolio_report(report_text, bot_token=None, chat_id=None):
    """
    Send portfolio report to Telegram
    
    This function will split the report into multiple messages if it's too long
    
    Args:
        report_text: Report text to send
        bot_token: Telegram bot token
        chat_id: Telegram chat ID to send message to
        
    Returns:
        True if successful, False otherwise
    """
    if not bot_token:
        bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not chat_id:
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        
    if not bot_token or not chat_id:
        logger.warning("Telegram bot token or chat ID not provided")
        return False
    
    # First send a header message
    header = "*Portfolio Tracker Report*\n" + "-" * 30
    send_telegram_message(header, bot_token, chat_id)
    
    # Telegram has a 4096 character limit per message
    # Split the report into chunks if needed
    max_length = 4000  # Leaving some buffer
    
    if len(report_text) <= max_length:
        return send_telegram_message("```\n" + report_text + "\n```", bot_token, chat_id)
    
    # If report is too long, save it to a file and send as document
    try:
        with open("portfolio_report.txt", "w") as f:
            f.write(report_text)
        
        return send_telegram_document(
            "portfolio_report.txt", 
            "Portfolio Tracker Report - See attached file", 
            bot_token, 
            chat_id
        )
    except Exception as e:
        logger.error(f"Error sending portfolio report: {e}")
        return False
