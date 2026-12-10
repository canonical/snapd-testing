import unittest

from common import config


class TestConfigDefaults(unittest.TestCase):
    def test_prediction_model_defaults_to_probabilistic(self):
        self.assertEqual(config.PREDICTION_MODEL, config.PREDICTION_MODEL_PROBABILISTIC)

    def test_refresh_and_maintenance_intervals(self):
        self.assertEqual(config.INCREMENTAL_REFRESH_INTERVAL_MINUTES, 30)
        self.assertEqual(config.DAILY_MAINTENANCE_INTERVAL_HOURS, 24)


if __name__ == "__main__":
    unittest.main()