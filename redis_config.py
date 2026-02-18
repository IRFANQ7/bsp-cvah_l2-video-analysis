import json
import redis

# Connect to Redis
redis_client = redis.Redis(host='localhost', port=6379, db=0)

# Configuration JSON with models and profiles
config_json = {
    "models": {
        "10mm_weights": "10mm_weights/10mm_rod_flapper_key_points.pt",
        "12mm_weights": "12mm_weights/12mm_rod_flapper_key_points.pt",
        "16mm_weights": "16mm_weights/16mm_rod_flapper_key_points.pt",
        "20mm_weights": "20mm_weights/20mm_rod_flapper_key_points.pt",
        "40mm_weights": "40mm_weights/40mm_rod_flapper_key_points.pt"
    },
    "profiles": {
        "10mm": {
            "static_base_coordinates": [393, 216],
            "vertical_movement_acceptable": 55,
            "vertical_movement_threshold": 60,
            "mm_shift_threshold": 10
        },
        # "12mm": {
        #     "static_base_coordinates": [517, 219],
        #     "vertical_movement_acceptable": 27,
        #     "vertical_movement_threshold": 28,
        #     "mm_shift_threshold": 5
          "12mm": {
            "static_base_coordinates": [510, 215],
            "vertical_movement_acceptable": 27,
            "vertical_movement_threshold": 28,
            "mm_shift_threshold": 5
        },
          "16mm": {
            "static_base_coordinates": [717, 196],
            "vertical_distance_limit": 28,
            "vertical_movement_acceptable": 28,
            "vertical_movement_threshold": None,
            "mm_shift_threshold": None
        # "16mm": {
        #     "static_base_coordinates": [717, 196],
        #     "vertical_distance_limit": 32,
        #     "vertical_movement_acceptable": 32,
        #     "vertical_movement_threshold": None,
        #     "mm_shift_threshold": None
        },
          "20mm": {
            "static_base_coordinates": [799, 191],
            "vertical_distance_limit": 45,
            "vertical_movement_acceptable": 55,
            "vertical_movement_threshold": None,
            "mm_shift_threshold": 15
        # "20mm": {
        #     "static_base_coordinates": [799, 191],
        #     "vertical_distance_limit": 20,
        #     "vertical_movement_acceptable": 35,
        #     "vertical_movement_threshold": None,
        #     "mm_shift_threshold": None
        },
        "40mm": {
            "static_base_coordinates": [780, 245],
            "vertical_distance_limit": 50,
            "vertical_movement_acceptable": None,
            "vertical_movement_threshold": None,
            "mm_shift_threshold": None
        }
    }
}


# Store config in Redis
redis_client.set("profile_config", json.dumps(config_json))
print("Configuration stored in Redis!")

# Function to retrieve config
def get_config():
    config_data = redis_client.get("profile_config")
    if config_data:
        return json.loads(config_data)
    else:
        print("No configuration found in Redis.")
        return None

# Retrieve the configuration
retrieved_config = get_config()
if retrieved_config:
    # Access the models section of the retrieved config
    models = retrieved_config.get("models", {})
    
    # Access the profiles section of the retrieved config
    profiles = retrieved_config.get("profiles", {})
    
    # Print the models and profiles
    print("Models:", json.dumps(models, indent=4))
    print("Profiles:", json.dumps(profiles, indent=4))
