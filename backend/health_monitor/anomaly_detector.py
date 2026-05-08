import numpy as np
from sklearn.ensemble import IsolationForest
from collections import deque
from threading import Lock
class HealthAnomalyDetector:
    """Lightweight anomaly detector optimized for edge deployment."""
    # Normal ranges for vital signs [min, max]
    NORMAL_RANGES = {
        'heart_rate': (60, 100),
        'blood_pressure_systolic': (90, 120),
        'blood_pressure_diastolic': (60, 80),
        'oxygen_saturation': (95, 100),
        'body_temperature': (36.1, 37.2),
        'respiratory_rate': (12, 20),
    }
    def __init__(self, window_size=50, contamination=0.1):
        self.window_size = window_size
        self.contamination = contamination
        self.history = deque(maxlen=window_size)
        self.model = None
        self.lock = Lock()
        self._warmup_count = 0
        self._min_samples = 10
    def _extract_features(self, reading):
        """Convert reading dict to feature vector."""
        return np.array([[
            reading.get('heart_rate', 70),
            reading.get('blood_pressure_systolic', 120),
            reading.get('blood_pressure_diastolic', 80),
            reading.get('oxygen_saturation', 98),
            reading.get('body_temperature', 36.6),
            reading.get('respiratory_rate', 16),
        ]])
    def _rule_based_check(self, reading):
        """Rule-based anomaly detection for critical thresholds."""
        anomalies = []
        severity = 'low'
        for vital, (min_val, max_val) in self.NORMAL_RANGES.items():
            val = reading.get(vital)
            if val is None:
                continue
            if val < min_val or val > max_val:
                deviation = min(abs(val - min_val), abs(val - max_val))
                if vital in ['oxygen_saturation'] and val < 90:
                    severity = 'critical'
                elif vital in ['heart_rate', 'oxygen_saturation']:
                    severity = 'high' if deviation > 10 else 'medium'
                anomalies.append({
                    'vital': vital,
                    'value': val,
                    'normal_range': [min_val, max_val],
                    'deviation': round(deviation, 2),
                })
        return anomalies, severity
    def _fit_if_ready(self):
        """Train Isolation Forest when enough samples collected."""
        if len(self.history) >= self._min_samples and self.model is None:
            X = np.array([list(h) for h in self.history])
            self.model = IsolationForest(
                contamination=self.contamination,
                random_state=42,
                n_estimators=50,
            )
            self.model.fit(X)
    def detect(self, reading):
        """
        Detect anomalies in a health reading.
        Returns: (is_anomaly, score, details)
        """
        with self.lock:
            feature_vec = self._extract_features(reading)[0]
            self.history.append(feature_vec)
            
            # Rule-based check first (fast, interpretable)
            rule_anomalies, rule_severity = self._rule_based_check(reading)
            
            # ML-based check (when we have enough history)
            ml_score = 0.0
            ml_anomaly = False
            
            self._fit_if_ready()
            
            if self.model is not None:
                pred = self.model.predict(self._extract_features(reading))
                ml_score = float(self.model.score_samples(self._extract_features(reading))[0])
                ml_anomaly = pred[0] == -1
            
            # Combine results
            is_anomaly = len(rule_anomalies) > 0 or ml_anomaly
            score = ml_score if self.model else (1.0 if rule_anomalies else 0.0)
            
            details = {
                'rule_based': rule_anomalies,
                'rule_severity': rule_severity if rule_anomalies else None,
                'ml_score': round(ml_score, 4),
                'ml_anomaly': ml_anomaly,
            }
            
            return is_anomaly, score, details


# Singleton instance for the app
_detector = HealthAnomalyDetector()


def get_detector():
    return _detector
