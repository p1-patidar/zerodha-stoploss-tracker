import requests
import json
import os
import logging

logger = logging.getLogger(__name__)

def save_to_gist(data, gist_id=None, github_token=None):
    """
    Save data to a GitHub Gist
    
    Args:
        data: Dictionary to save as JSON
        gist_id: Existing Gist ID to update (if None, creates a new Gist)
        github_token: GitHub personal access token
        
    Returns:
        Gist ID (string)
    """
    if not github_token:
        github_token = os.environ.get("GITHUB_TOKEN")
        if not github_token:
            logger.warning("No GitHub token provided, falling back to local storage")
            return None
    
    headers = {
        'Authorization': f'token {github_token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    payload = {
        'files': {
            'sl_data.json': {
                'content': json.dumps(data, indent=2)
            }
        }
    }
    
    try:
        # If gist_id is provided, update existing gist, otherwise create new
        if gist_id:
            logger.info(f"Updating existing Gist: {gist_id}")
            response = requests.patch(
                f'https://api.github.com/gists/{gist_id}', 
                headers=headers, 
                json=payload
            )
        else:
            logger.info("Creating new Gist")
            payload['description'] = 'Portfolio Tracker Data'
            payload['public'] = False
            response = requests.post(
                'https://api.github.com/gists', 
                headers=headers, 
                json=payload
            )
            
        if response.status_code not in (200, 201):
            logger.error(f"GitHub API error: {response.status_code} - {response.text}")
            return None
            
        response_data = response.json()
        new_gist_id = response_data.get('id')
        
        if not gist_id:
            logger.info(f"Created new Gist with ID: {new_gist_id}")
        
        return new_gist_id
        
    except Exception as e:
        logger.error(f"Error saving to Gist: {e}")
        return None


def load_from_gist(gist_id, github_token=None):
    """
    Load data from a GitHub Gist
    
    Args:
        gist_id: ID of the Gist to load
        github_token: GitHub personal access token (optional for public gists)
        
    Returns:
        Dictionary loaded from JSON data
    """
    if not gist_id:
        logger.warning("No Gist ID provided")
        return None
        
    if not github_token:
        github_token = os.environ.get("GITHUB_TOKEN")
    
    headers = {}
    if github_token:
        headers['Authorization'] = f'token {github_token}'
    
    try:
        logger.info(f"Loading data from Gist: {gist_id}")
        response = requests.get(
            f'https://api.github.com/gists/{gist_id}', 
            headers=headers
        )
        
        if response.status_code != 200:
            logger.error(f"GitHub API error: {response.status_code} - {response.text}")
            return None
            
        gist_data = response.json()
        
        if 'files' not in gist_data or 'sl_data.json' not in gist_data['files']:
            logger.error("Gist does not contain expected file")
            return None
            
        content = gist_data['files']['sl_data.json']['content']
        return json.loads(content)
        
    except Exception as e:
        logger.error(f"Error loading from Gist: {e}")
        return None
