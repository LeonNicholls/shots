import os
import json
from datetime import datetime

class PythonTrailWriter:
    def __init__(self, governance_dir):
        self.governance_dir = governance_dir
        self.decisions_path = os.path.join(governance_dir, 'decisions.jsonl')
        
    def record(self, run_id, phase, decision_type, subject, chosen, alternatives=None, confidence=None, rule=None, inputs_hash=None):
        try:
            if not os.path.exists(self.governance_dir):
                os.makedirs(self.governance_dir, exist_ok=True)
                
            entry = {
                "ts": datetime.utcnow().isoformat() + "Z",
                "run_id": run_id,
                "phase": phase,
                "decision_type": decision_type,
                "subject": subject,
                "chosen": str(chosen),
            }
            
            if alternatives is not None:
                entry["alternatives"] = alternatives
            if confidence is not None:
                entry["confidence"] = confidence
            if rule is not None:
                entry["rule"] = rule
            if inputs_hash is not None:
                entry["inputs_hash"] = inputs_hash
                
            line = json.dumps(entry) + '\n'
            # Use append mode which utilizes O_APPEND under the hood
            with open(self.decisions_path, 'a', encoding='utf-8') as f:
                f.write(line)
        except Exception as e:
            # DT-4: instrumentation must never fail the pipeline
            print(f"⚠️ [PythonTrailWriter Warning] Best-effort append failed: {e}")

def record_decision(governance_dir, run_id, phase, decision_type, subject, chosen, alternatives=None, confidence=None, rule=None, inputs_hash=None):
    writer = PythonTrailWriter(governance_dir)
    writer.record(run_id, phase, decision_type, subject, chosen, alternatives, confidence, rule, inputs_hash)
