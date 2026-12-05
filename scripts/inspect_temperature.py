import pandas as pd
from src.config import ROOT

frame = pd.read_csv(ROOT / "data/city_temperature.csv")
ny = frame[(frame["City"] == "New York") & frame["Year"].between(2020, 2024)]
print("New York daily records:", len(ny))
print(ny.groupby("Year").size().to_string())
print("\nMonthly temperature averages (F), 2020-2024:")
print(ny.groupby("Month")["AvgTemperature"].mean().round(2).to_string())
print("\nThis is a temperature inspection, not the completed Task 6 ranking.")
