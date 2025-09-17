
import os
import json
import zipfile
import tempfile
import shutil
import asyncio
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
import logging
from itertools import cycle

from telethon import TelegramClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class SessionsProcessor:
    proxy_cycle = None

    def __init__(self, max_concurrent: int = 2):
        self.max_concurrent = max_concurrent
        self._load_proxies()
    
    def _load_proxies(self):
        proxy_file = "proxies.txt"
        proxies = []
        
        if os.path.exists(proxy_file):
            try:
                with open(proxy_file, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#'):
                            proxies.append(line)
                
                if proxies:
                    self.proxy_cycle = cycle(proxies)
                    
            except Exception as e:
                logger.error(f"Ошибка чтения файла прокси: {e}")
    
    def _get_next_proxy(self):
        if self.proxy_cycle:
            return next(self.proxy_cycle)
        return None

    async def process_archive(self, archive_path: str) -> Dict[str, Any]:
        temp_dir = tempfile.mkdtemp(prefix="sessions_")
        
        try:
            await self._extract_archive(archive_path, temp_dir)
            
            results = await self.process_folder(temp_dir)
            
            return results
            
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
    
    async def _extract_archive(self, archive_path: str, extract_to: str):
        try:
            if archive_path.lower().endswith('.zip'):
                with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                    zip_ref.extractall(extract_to)
            else:
                raise ValueError(f"Неподдерживаемый формат архива. Поддерживается только ZIP.")
                
        except Exception as e:
            logger.error(f"Ошибка извлечения архива: {e}")
            raise e
    
    async def process_folder(self, folder_path: str) -> Dict[str, Any]:
        
        results = {
            'success': [],
            'failed': [],
            'total': 0,
            'summary': {}
        }
        
        session_pairs = self._find_session_pairs(folder_path)
        results['total'] = len(session_pairs)
        
        semaphore = asyncio.Semaphore(self.max_concurrent)
        tasks = []
        
        async def process_with_semaphore(session_file, json_file):
            async with semaphore:
                return await self._process_single_session(session_file, json_file)
        
        for session_file, json_file in session_pairs:
            task = process_with_semaphore(session_file, json_file)
            tasks.append(task)
        
        if tasks:
            task_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            for i, task_result in enumerate(task_results):
                if isinstance(task_result, Exception):
                    error_result = {
                        'success': False,
                        'session_file': session_pairs[i][0],
                        'json_file': session_pairs[i][1],
                        'error': str(task_result),
                        'account_info': None
                    }
                    results['failed'].append(error_result)
                    logger.error(f"Ошибка при обработке {Path(session_pairs[i][1]).name}: {task_result}")
                else:
                    if task_result['success']:
                        results['success'].append(task_result)
                    else:
                        results['failed'].append(task_result)
                        logger.error(f"Ошибка: {task_result['error']}")
        
        results['summary'] = {
            'total_processed': len(session_pairs),
            'successful': len(results['success']),
            'failed': len(results['failed']),
            'success_rate': len(results['success']) / len(session_pairs) * 100 if session_pairs else 0
        }
        
        return results
    
    def _find_session_pairs(self, folder_path: str) -> List[Tuple[str, str]]:
        pairs = []
        
        all_files = []
        for root, _, files in os.walk(folder_path):
            for file in files:
                # игнор системных
                if not file.startswith('.') and not file.startswith('._'):
                    all_files.append(os.path.join(root, file))
        
        file_groups = {}
        for file_path in all_files:
            base_name = Path(file_path).stem
            ext = Path(file_path).suffix.lower()
            
            if base_name not in file_groups:
                file_groups[base_name] = {}
            
            file_groups[base_name][ext] = file_path
        
        for base_name, files in file_groups.items():
            if '.session' in files and '.json' in files:
                pairs.append((files['.session'], files['.json']))
        
        return pairs

    async def _process_single_session(self, session_file: str, json_file: str) -> Dict[str, Any]:
        result = {
            'success': False,
            'session_file': session_file,
            'json_file': json_file,
            'account_info': None,
            'error': None
        }
        
        client = None
        
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                session_data = json.load(f)
            
            api_id = session_data.get('app_id')
            api_hash = session_data.get('app_hash')
            
            device_model = session_data.get('device', None)
            system_version = session_data.get('sdk', None)
            app_version = session_data.get('app_version', None)
            lang_code = session_data.get('system_lang_pack', "en")
            
            if not api_id or not api_hash:
                result['error'] = "Отсутствуют API_ID или API_HASH в JSON файле"
                return result
            
            
            session_path = os.path.abspath(session_file).replace('.session', '')
            
            proxy_url = self._get_next_proxy()
            
            proxy_dict = self._parse_proxy_url(proxy_url) if proxy_url else None
            
            client = TelegramClient(
                session_path,
                api_id,
                api_hash,
                proxy=proxy_dict,
                device_model=device_model,
                system_version=system_version,
                app_version=app_version,
                lang_code=lang_code,
            )
            
            await client.connect()
            
            if await client.is_user_authorized():
                
                me = await client.get_me()
                
                spam_check_result = await self._check_spam_status(client)
                
                account_info = {
                    'id': me.id,
                    'phone': me.phone,
                    'username': me.username,
                    'first_name': me.first_name,
                    'last_name': me.last_name,
                    'spam_check': spam_check_result
                }
                
                result['success'] = True
                result['account_info'] = account_info
                
                
            else:
                result['error'] = "Сессия недействительна - требуется повторная авторизация"
                        
        except Exception as e:
            result['error'] = f"Ошибка обработки: {str(e)}"
            logger.error(f"❌ Ошибка: {e}")
            
        finally:
            if client:
                try:
                    await client.disconnect()
                except:
                    pass
        
        return result
    
    async def _check_spam_status(self, client: TelegramClient) -> Dict[str, Any]:
        spam_result = {
            'checked': False,
            'message': None,
            'buttons': [],
            'error': None
        }
        
        try:
            
            async with client.conversation('@SpamBot', timeout=10) as conv:
                await conv.send_message('/start')
                
                try:
                    response = await conv.get_response()
                    
                    if response is None:
                        spam_result['error'] = "SpamBot не ответил (response is None)"
                        return spam_result
                    
                    
                    spam_result['checked'] = True
                    spam_result['message'] = response.text or "Пустой ответ"
                    
                    if response.reply_markup and hasattr(response.reply_markup, 'rows'):
                        buttons = []
                        for row in response.reply_markup.rows:
                            row_buttons = []
                            for button in row.buttons:
                                if hasattr(button, 'text'):
                                    button_info = {
                                        'text': button.text,
                                        'callback_data': getattr(button, 'data', None),
                                        'url': getattr(button, 'url', None)
                                    }
                                    row_buttons.append(button_info)
                            if row_buttons:
                                buttons.append(row_buttons)
                        spam_result['buttons'] = buttons
                    
                        
                except asyncio.TimeoutError:
                    spam_result['error'] = "Timeout: SpamBot не ответил в течение 10 секунд"
                except Exception as conv_error:
                    spam_result['error'] = f"Ошибка в conversation: {str(conv_error)}"
                finally:
                    try:
                        await conv.cancel()
                    except:
                        pass
                
        except Exception as e:
            spam_result['error'] = f"Ошибка при проверке SpamBot: {str(e)}"
        
        return spam_result
    
    def _parse_proxy_url(self, proxy_url: str) -> Optional[Dict[str, Any]]:
        try:
            from urllib.parse import urlparse
            
            parsed = urlparse(proxy_url)
            
            if not parsed.scheme or not parsed.hostname or not parsed.port:
                return None
            
            proxy_dict = {
                'proxy_type': parsed.scheme.lower(),
                'addr': parsed.hostname,
                'port': parsed.port
            }
            
            if parsed.username and parsed.password:
                proxy_dict['username'] = parsed.username
                proxy_dict['password'] = parsed.password
            
            if proxy_dict['proxy_type'] == 'socks':
                proxy_dict['proxy_type'] = 'socks5'
                
            return proxy_dict
            
        except Exception as e:
            logger.error(f"Ошибка парсинга прокси {proxy_url}: {e}")
            return None
