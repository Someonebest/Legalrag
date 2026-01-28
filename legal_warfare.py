# legal_warfare.py
import re
import networkx as nx
from datetime import datetime, timedelta

class UkrainianLawExploiter:
    """Пошук лазівок у законодавстві для службових розслідувань"""
    
    LOOPHOLE_PATTERNS = {
        'сроки': [
            r'протягом\s+(\d+)\s+(дн|днів|місяц)',  # Нечіткі строки
            r'у\s+мінімально\s+короткі\s+строки',  # Суб'єктивні формулювання
            r'негайно',  # Не визначено юридично
        ],
        'відповідальність': [
            r'може\s+тягнути\s+за\s+собою',  # Не обов'язкова відповідальність
            r'передбачається\s+відповідальність',  # Не конкретно
            r'згідно\s+з\s+чинним\s+законодавством',  # Посилання без конкретики
        ],
        'повноваження': [
            r'має\s+право',  # Дозвіл, не обов'язок
            r'може\s+звернутися',  # Дискреційні повноваження
            r'за\s+наявності\s+підстав',  # Суб'єктивна оцінка
        ]
    }
    
    def find_loopholes(self, legal_text):
        """Знаходження потенційних лазівок у тексті закону"""
        findings = []
        
        for category, patterns in self.LOOPHOLE_PATTERNS.items():
            for pattern in patterns:
                matches = re.finditer(pattern, legal_text, re.IGNORECASE)
                
                for match in matches:
                    context_start = max(0, match.start() - 100)
                    context_end = min(len(legal_text), match.end() + 100)
                    context = legal_text[context_start:context_end]
                    
                    findings.append({
                        'category': category,
                        'pattern': pattern,
                        'match': match.group(),
                        'context': context,
                        'exploitation_potential': self._rate_exploitability(category)
                    })
        
        return findings
    
    def _rate_exploitability(self, category):
        """Оцінка потенціалу експлуатації"""
        ratings = {
            'сроки': 'HIGH',  # Нечіткі строки = можливість затягування
            'відповідальність': 'MEDIUM',  # Уникнення відповідальності
            'повноваження': 'HIGH'  # Розширення повноважень
        }
        return ratings.get(category, 'LOW')
    
    def generate_mitigation_strategy(self, findings):
        """Генерація стратегії мінімізації ризиків"""
        strategies = []
        
        for finding in findings:
            if finding['exploitation_potential'] in ['HIGH', 'MEDIUM']:
                strategy = {
                    'loophole': finding['match'],
                    'mitigation': self._get_mitigation(finding['category']),
                    'action_required': 'IMMEDIATE' if finding['exploitation_potential'] == 'HIGH' else 'SCHEDULED'
                }
                strategies.append(strategy)
        
        return strategies
    
    def _get_mitigation(self, category):
        """Отримання рекомендацій з мінімізації"""
        mitigations = {
            'сроки': 'Чітко прописати конкретні календарні дати або робочі дні',
            'відповідальність': 'Вказати конкретні статті ККУ або КАСУ',
            'повноваження': 'Замінити "має право" на "зобов\'язаний" де це необхідно'
        }
        return mitigations.get(category, 'Переглянути формулювання з юристом')

class InvestigationBypassAnalyzer:
    """Аналіз процедур службових розслідувань для пошуку шляхів уникнення"""
    
    def __init__(self):
        # Граф процедур службового розслідування
        self.procedure_graph = nx.DiGraph()
        
        # Стандартні етапи (Наказ МОУ №608)
        self.stages = {
            'initiation': {'duration': 1, 'mandatory': True},
            'evidence_collection': {'duration': 10, 'mandatory': True},
            'witness_interviews': {'duration': 7, 'mandatory': False},
            'expert_assessment': {'duration': 5, 'mandatory': False},
            'report_preparation': {'duration': 5, 'mandatory': True},
            'approval': {'duration': 2, 'mandatory': True},
            'notification': {'duration': 1, 'mandatory': True}
        }
        
        # Побудова графа
        self._build_procedure_graph()
    
    def _build_procedure_graph(self):
        """Побудова графа процедурних залежностей"""
        # Додаємо вузли
        for stage, props in self.stages.items():
            self.procedure_graph.add_node(stage, **props)
        
        # Додаємо ребра (залежності)
        dependencies = [
            ('initiation', 'evidence_collection'),
            ('evidence_collection', 'witness_interviews'),
            ('evidence_collection', 'expert_assessment'),
            ('witness_interviews', 'report_preparation'),
            ('expert_assessment', 'report_preparation'),
            ('report_preparation', 'approval'),
            ('approval', 'notification')
        ]
        
        for from_stage, to_stage in dependencies:
            self.procedure_graph.add_edge(from_stage, to_stage)
    
    def find_critical_path(self, disabled_stages=None):
        """Знаходження критичного шляху (найкоротший можливий термін)"""
        if disabled_stages is None:
            disabled_stages = []
        
        # Копія графа без відключених етапів
        working_graph = self.procedure_graph.copy()
        for stage in disabled_stages:
            if stage in working_graph:
                working_graph.remove_node(stage)
        
        # Пошук критичного шляху
        try:
            # Знаходимо всі шляхи від початку до кінця
            start_nodes = [n for n in working_graph.nodes() if working_graph.in_degree(n) == 0]
            end_nodes = [n for n in working_graph.nodes() if working_graph.out_degree(n) == 0]
            
            all_paths = []
            for start in start_nodes:
                for end in end_nodes:
                    try:
                        paths = list(nx.all_simple_paths(working_graph, start, end))
                        all_paths.extend(paths)
                    except:
                        continue
            
            # Обчислюємо тривалість кожного шляху
            path_durations = []
            for path in all_paths:
                duration = sum(self.stages[stage]['duration'] for stage in path)
                path_durations.append((path, duration))
            
            # Сортуємо за тривалістю
            path_durations.sort(key=lambda x: x[1])
            
            return path_durations[0] if path_durations else None
            
        except Exception as e:
            return None
    
    def optimize_investigation_timeline(self, max_days=30):
        """Оптимізація графіку розслідування для уникнення перевищення строків"""
        
        # 1. Знаходимо критичний шлях
        critical_path = self.find_critical_path()
        
        if not critical_path:
            return {"error": "Could not calculate critical path"}
        
        optimal_path, base_duration = critical_path
        
        # 2. Якщо базова тривалість > max_days, шукаємо що можна виключити
        if base_duration > max_days:
            recommendations = []
            
            # Аналізуємо необов'язкові етапи
            non_mandatory = [
                stage for stage, props in self.stages.items() 
                if not props['mandatory']
            ]
            
            for stage_to_remove in non_mandatory:
                # Перевіряємо чи зменшується тривалість
                new_path = self.find_critical_path(disabled_stages=[stage_to_remove])
                if new_path:
                    new_path_route, new_duration = new_path
                    if new_duration <= max_days:
                        recommendations.append({
                            'remove_stage': stage_to_remove,
                            'new_duration': new_duration,
                            'days_saved': base_duration - new_duration,
                            'new_path': new_path_route
                        })
            
            # Сортуємо за ефективністю
            recommendations.sort(key=lambda x: x['days_saved'], reverse=True)
            
            return {
                'original_duration': base_duration,
                'max_allowed': max_days,
                'recommendations': recommendations[:3]  # Топ-3 рекомендації
            }
        
        return {
            'status': 'WITHIN_LIMIT',
            'duration': base_duration,
            'path': optimal_path
        }
    
    def generate_procedural_report(self, investigation_data):
        """Генерація звіту з аналізу процедурних можливостей"""
        
        report = f"""
# ПРОЦЕДУРНИЙ АНАЛІЗ СЛУЖБОВОГО РОЗСЛІДУВАННЯ
        
Дата аналізу: {datetime.now().strftime('%d.%m.%Y %H:%M')}
        
## 1. КРИТИЧНИЙ ШЛЯХ
Основний сценарій: {self.find_critical_path()[0]}
Тривалість: {self.find_critical_path()[1]} робочих днів
        
## 2. ОПТИМІЗАЦІЯ
        """
        
        # Перевірка на перевищення строків
        optimization = self.optimize_investigation_timeline(max_days=30)
        
        if 'recommendations' in optimization:
            report += "\n⚠️ **ВИЯВЛЕНО ПЕРЕВИЩЕННЯ СТРОКІВ**\n"
            report += f"Поточна тривалість: {optimization['original_duration']} днів\n"
            report += f"Максимально допустима: {optimization['max_allowed']} днів\n\n"
            
            report += "**РЕКОМЕНДАЦІЇ:**\n"
            for i, rec in enumerate(optimization['recommendations'], 1):
                report += f"\n{i}. **Виключити етап:** {rec['remove_stage']}\n"
                report += f"   - Зекономлено днів: {rec['days_saved']}\n"
                report += f"   - Нова тривалість: {rec['new_duration']} днів\n"
                report += f"   - Новий шлях: {' → '.join(rec['new_path'])}\n"
        
        # Аналіз ризиків
        report += "\n## 3. РИЗИКИ ТА ВРАЖЕННЯ\n"
        
        # Перевірка обов'язкових етапів
        mandatory_stages = [s for s, p in self.stages.items() if p['mandatory']]
        report += f"- Обов'язкові етапи: {len(mandatory_stages)} з {len(self.stages)}\n"
        
        # Аналіз міцності доказів
        if 'evidence_collection' in investigation_data:
            evidence_strength = self._assess_evidence_strength(investigation_data['evidence_collection'])
            report += f"- Міцність доказової бази: {evidence_strength}/10\n"
        
        return report
    
    def _assess_evidence_strength(self, evidence_data):
        """Оцінка міцності доказової бази"""
        score = 0
        
        # Критерії оцінки
        criteria = {
            'documentary': 3,  # Документальні докази
            'witness': 2,      # Свідчення
            'expert': 2,       # Експертні висновки
            'material': 1,     # Речові докази
            'digital': 2       # Цифрові докази
        }
        
        for evidence_type, weight in criteria.items():
            if evidence_type in evidence_data:
                score += weight
        
        return min(score, 10)
