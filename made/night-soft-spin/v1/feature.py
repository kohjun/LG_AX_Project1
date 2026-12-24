def feature(washer):
    start_hour = washer.hour()
    if start_hour >= 22 or start_hour < 7:
        washer.spin(400.0, 10)
    else:
        washer.spin(800.0, 10)
