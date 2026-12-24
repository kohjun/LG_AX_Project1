def feature(washer):
    hour = washer.hour()
    if hour >= 22 or hour < 7:
        washer.spin(400, 5)
    else:
        washer.spin(1000, 5)
