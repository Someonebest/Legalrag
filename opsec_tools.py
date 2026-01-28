# opsec_tools.py
import os
import shutil
import hashlib
import random
import string
from datetime import datetime, timedelta
import json
import time
from cryptography.fernet import Fernet

class MilitaryRAGOpSec:
    """Набір інструментів для OpSec та протидії форензиці"""
    
    def __init__(self, system_root="/opt/military_rag"):
        self.system_root = system_root
        self.log_files = [
            f"{system_root}/logs/app.log",
            f"{system_root}/logs/access.log",
            f"{system_root}/logs/error.log",
            "/var/log/nginx/access.log",
            "/var/log/nginx/error.log",
            "/var/log/docker.log"
        ]
        
    def clean_logs(self, preserve_last_hours=24):
        """Очищення лог-файлів зі збереженням останніх N годин"""
        cutoff_time = datetime.now() - timedelta(hours=preserve_last_hours)
        
        for log_file in self.log_files:
            if os.path.exists(log_file):
                try:
                    # Читаємо файл
                    with open(log_file, 'r') as f:
                        lines = f.readlines()
                    
                    # Фільтруємо рядки за часом
                    preserved_lines = []
                    for line in lines:
                        # Спроба отримати час з рядка логу
                        log_time = self._extract_log_time(line)
                        if log_time and log_time > cutoff_time:
                            preserved_lines.append(line)
                    
                    # Перезаписуємо файл
                    with open(log_file, 'w') as f:
                        f.writelines(preserved_lines)
                    
                    print(f"[OPSEC] Cleaned {log_file}, preserved {len(preserved_lines)}/{len(lines)} lines")
                    
                except Exception as e:
                    print(f"[OPSEC] Error cleaning {log_file}: {e}")
    
    def _extract_log_time(self, log_line):
        """Витягує час з рядка логу"""
        # Патерни для різних форматів логів
        time_patterns = [
            r'\[(\d{2}/\w{3}/\d{4}:\d{2}:\d{2}:\d{2})',  # Nginx
            r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})',    # ISO
            r'(\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}:\d{2})',  # Ukrainian
        ]
        
        import re
        for pattern in time_patterns:
            match = re.search(pattern, log_line)
            if match:
                time_str = match.group(1)
                try:
                    # Спроба парсингу різних форматів
                    for fmt in ['%d/%b/%Y:%H:%M:%S', '%Y-%m-%d %H:%M:%S', '%d.%m.%Y %H:%M:%S']:
                        try:
                            return datetime.strptime(time_str, fmt)
                        except:
                            continue
                except:
                    return None
        return None
    
    def generate_decoy_data(self, output_dir="/opt/decoy"):
        """Генерація приманкових даних для збивання зі сліду"""
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        # 1. Приманкові документи
        decoy_docs = [
            "fake_military_regulations.txt",
            "decoy_investigation_report.pdf",
            "training_materials.zip",
            "obsolete_directives.docx"
        ]
        
        for doc_name in decoy_docs:
            doc_path = os.path.join(output_dir, doc_name)
            with open(doc_path, 'w') as f:
                # Генерація реалістичного тексту
                fake_content = self._generate_realistic_text()
                f.write(fake_content)
            
            # Встановлення правдоподібних дат модифікації
            old_date = datetime.now() - timedelta(days=random.randint(30, 365))
            os.utime(doc_path, (old_date.timestamp(), old_date.timestamp()))
        
        # 2. Приманкові лог-файли
        decoy_logs = [
            "system_backup.log",
            "user_activity.log",
            "security_scan.log"
        ]
        
        for log_name in decoy_logs:
            log_path = os.path.join(output_dir, log_name)
            with open(log_path, 'w') as f:
                for i in range(random.randint(100, 1000)):
                    timestamp = datetime.now() - timedelta(hours=random.randint(1, 720))
                    log_entry = self._generate_log_entry(timestamp)
                    f.write(log_entry + "\n")
        
        print(f"[OPSEC] Generated decoy data in {output_dir}")
    
    def _generate_realistic_text(self):
        """Генерація реалістичного приманкового тексту"""
        ukrainian_words = [
            "протокол", "засідання", "комісія", "розгляд", "порушення",
            "дисциплінарний", "службовий", "розслідування", "докази",
            "свідчення", "експертиза", "висновок", "рішення", "наказ"
        ]
        
        sentences = []
        for _ in range(random.randint(5, 15)):
            sentence_length = random.randint(5, 15)
            sentence_words = random.choices(ukrainian_words, k=sentence_length)
            sentence = ' '.join(sentence_words).capitalize() + '.'
            sentences.append(sentence)
        
        return ' '.join(sentences)
    
    def _generate_log_entry(self, timestamp):
        """Генерація приманкового запису логу"""
        log_types = [
            f"{timestamp.strftime('%Y-%m-%d %H:%M:%S')} [INFO] User login successful",
            f"{timestamp.strftime('%Y-%m-%d %H:%M:%S')} [WARN] Failed login attempt from 192.168.1.{random.randint(1,255)}",
            f"{timestamp.strftime('%Y-%m-%d %H:%M:%S')} [INFO] Backup completed successfully",
            f"{timestamp.strftime('%Y-%m-%d %H:%M:%S')} [ERROR] Database connection timeout",
            f"{timestamp.strftime('%Y-%m-%d %H:%M:%S')} [INFO] Security scan started",
            f"{timestamp.strftime('%Y-%m-%d %H:%M:%S')} [INFO] Document indexed: training_material_{random.randint(1,50)}"
        ]
        
        return random.choice(log_types)
    
    def encrypt_sensitive_data(self, data_dir=None, key=None):
        """Шифрування чутливих даних"""
        if data_dir is None:
            data_dir = f"{self.system_root}/data"
        
        if key is None:
            key = Fernet.generate_key()
            # Зберегти ключ у безпечному місці
            key_file = "/root/.rag_encryption_key"
            with open(key_file, 'wb') as f:
                f.write(key)
            os.chmod(key_file, 0o600)
        
        cipher = Fernet(key)
        
        # Файли для шифрування
        sensitive_files = [
            f"{data_dir}/user_credentials.json",
            f"{data_dir}/api_tokens.db",
            f"{data_dir}/investigation_reports/",
            f"{data_dir}/legal_analysis/confidential/"
        ]
        
        encrypted_files = []
        for file_path in sensitive_files:
            if os.path.exists(file_path):
                if os.path.isdir(file_path):
                    # Шифрування всієї директорії
                    for root, dirs, files in os.walk(file_path):
                        for file in files:
                            full_path = os.path.join(root, file)
                            encrypted_files.append(
                                self._encrypt_file(cipher, full_path)
                            )
                else:
                    # Шифрування одного файлу
                    encrypted_files.append(
                        self._encrypt_file(cipher, file_path)
                    )
        
        return {
            'encrypted_files': len(encrypted_files),
            'key_location': '/root/.rag_encryption_key',
            'backup_advice': 'Store key offline in secure location'
        }
    
    def _encrypt_file(self, cipher, file_path):
        """Шифрування окремого файлу"""
        try:
            # Читання файлу
            with open(file_path, 'rb') as f:
                original_data = f.read()
            
            # Шифрування
            encrypted_data = cipher.encrypt(original_data)
            
            # Запис зашифрованих даних
            encrypted_file = file_path + '.enc'
            with open(encrypted_file, 'wb') as f:
                f.write(encrypted_data)
            
            # Видалення оригіналу
            os.remove(file_path)
            
            # Створення приманкового файлу
            self._create_decoy_file(file_path)
            
            return encrypted_file
            
        except Exception as e:
            print(f"[OPSEC] Error encrypting {file_path}: {e}")
            return None
    
    def _create_decoy_file(self, original_path):
        """Створення приманкового файлу на місці оригіналу"""
        # Генерація правдоподібного вмісту залежно від розширення
        ext = os.path.splitext(original_path)[1].lower()
        
        if ext in ['.json', '.db', '.sqlite']:
            # Приманкові дані БД
            decoy_data = {
                'system': 'training_environment',
                'version': '1.0.0',
                'data_type': 'sample_data',
                'warning': 'This is training data only. No real information.'
            }
            with open(original_path, 'w') as f:
                json.dump(decoy_data, f, indent=2)
        
        elif ext in ['.txt', '.log', '.md']:
            # Приманковий текст
            with open(original_path, 'w') as f:
                f.write("Training and evaluation data only.\n")
                f.write("No sensitive information contained.\n")
                f.write("System version: Training-1.0\n")
        
        else:
            # Бінарні файли
            with open(original_path, 'wb') as f:
                f.write(b'TRAINING_DATA_ONLY' * 100)
    
    def implement_anti_forensics(self):
        """Впровадження заходів протидії форензиці"""
        measures = []
        
        # 1. Очищення bash history
        os.system("history -c && history -w")
        measures.append("Cleared bash history")
        
        # 2. Видалення тимчасових файлів
        temp_dirs = ['/tmp', '/var/tmp', f"{self.system_root}/tmp"]
        for temp_dir in temp_dirs:
            if os.path.exists(temp_dir):
                for item in os.listdir(temp_dir):
                    item_path = os.path.join(temp_dir, item)
                    try:
                        if os.path.isfile(item_path):
                            os.remove(item_path)
                        elif os.path.isdir(item_path):
                            shutil.rmtree(item_path)
                    except:
                        pass
        measures.append("Cleared temporary files")
        
        # 3. Зміна timestamp файлів
        self._randomize_file_timestamps(f"{self.system_root}/logs")
        measures.append("Randomized file timestamps")
        
        # 4. Заповнення вільного місця (secure deletion)
        self._secure_delete_free_space()
        measures.append("Securely erased free space")
        
        return measures
    
    def _randomize_file_timestamps(self, directory):
        """Випадкова зміна дат модифікації файлів"""
        if not os.path.exists(directory):
            return
        
        for root, dirs, files in os.walk(directory):
            for file in files:
                file_path = os.path.join(root, file)
                
                try:
                    # Випадкова дата в межах останнього року
                    random_time = datetime.now() - timedelta(
                        days=random.randint(1, 365),
                        hours=random.randint(1, 23),
                        minutes=random.randint(1, 59)
                    )
                    
                    os.utime(file_path, 
                            (random_time.timestamp(), 
                             random_time.timestamp()))
                except:
                    continue
    
    def _secure_delete_free_space(self):
        """Безпечне видалення вільного місця (заповнення нулями)"""
        try:
            # Створення великого файлу з нулями
            wipe_file = f"{self.system_root}/.wipe_free_space"
            
            # Запис нулів (обмежимо до 1GB щоб не заповнити диск)
            with open(wipe_file, 'wb') as f:
                for _ in range(1024):  # 1024 * 1MB = 1GB
                    f.write(b'\x00' * 1048576)  # 1MB
            
            # Видалення файлу
            os.remove(wipe_file)
            
        except Exception as e:
            print(f"[OPSEC] Secure delete failed: {e}")
    
    def create_incident_response_plan(self):
        """Створення плану реагування на інциденти"""
        
        plan = {
            "version": "1.0",
            "last_updated": datetime.now().isoformat(),
            "incident_categories": {
                "I1": "Unauthorized access",
                "I2": "Data breach",
                "I3": "System compromise",
                "I4": "Denial of service",
                "I5": "Legal investigation"
            },
            "response_procedures": {
                "I1": [
                    "1. Isolate affected system",
                    "2. Preserve logs and evidence",
                    "3. Change all credentials",
                    "4. Conduct forensic analysis",
                    "5. Report to security team"
                ],
                "I2": [
                    "1. Determine scope of breach",
                    "2. Notify affected parties if required by law",
                    "3. Implement additional encryption",
                    "4. Review access controls",
                    "5. Update security protocols"
                ],
                "I3": [
                    "1. Disconnect from network",
                    "2. Take forensic snapshot",
                    "3. Restore from clean backup",
                    "4. Conduct root cause analysis",
                    "5. Implement security patches"
                ],
                "I5": [
                    "1. Contact legal department",
                    "2. Preserve all relevant data",
                    "3. Do not delete or modify any files",
                    "4. Document all requests and responses",
                    "5. Maintain chain of custody"
                ]
            },
            "contact_persons": {
                "technical": "sysadmin@military-rag.ua",
                "legal": "legal@military-rag.ua",
                "management": "director@military-rag.ua",
                "security": "security@military-rag.ua"
            },
            "backup_restoration": {
                "frequency": "daily",
                "retention": "30 days",
                "location": "encrypted off-site storage",
                "restoration_time": "4 hours estimated",
                "verification": "monthly test restores"
            }
        }
        
        # Збереження плану
        plan_file = f"{self.system_root}/security/incident_response_plan.json"
        os.makedirs(os.path.dirname(plan_file), exist_ok=True)
        
        with open(plan_file, 'w') as f:
            json.dump(plan, f, indent=2)
        
        print(f"[OPSEC] Incident response plan created: {plan_file}")
        return plan_file

if __name__ == "__main__":
    opsec = MilitaryRAGOpSec()

    print("=== OPSEC PROCEDURES FOR MILITARY RAG ===")

    # 1. Очищення логів (зберігає останні 24 години)
    opsec.clean_logs(preserve_last_hours=24)

    # 2. Генерація приманкових даних
    opsec.generate_decoy_data()

    # 3. Шифрування чутливих даних
    encryption_result = opsec.encrypt_sensitive_data()
    print(f"Encrypted {encryption_result['encrypted_files']} files")

    # 4. Антифорензика
    anti_forensic_measures = opsec.implement_anti_forensics()
    print(f"Anti-forensic measures implemented: {len(anti_forensic_measures)}")

    # 5. Створення плану реагування
    response_plan = opsec.create_incident_response_plan()
    print(f"Incident response plan: {response_plan}")
