
# Import Required Libraries

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import os

from sklearn.preprocessing import LabelEncoder, MinMaxScaler
from sklearn.model_selection import train_test_split


# Load Dataset

df = pd.read_csv("data.csv")


# 1. Dataset Inspection

# Display first 5 rows
print("\nFirst 5 Rows:")
print(df.head())

# Display rows and columns
print("\nDataset Shape:")
print(df.shape)

# Display column names
print("\nColumn Names:")
print(df.columns)

# Display dataset information
print("\nDataset Information:")
df.info()

# Display statistical description
print("\nDataset Description:")
print(df.describe())


# 2. Missing Values Analysis

# Count missing values
print("\nMissing Values:")
print(df.isnull().sum())

# Calculate missing values percentage
print("\nMissing Values Percentage:")
print((df.isnull().sum() / len(df)) * 100)


# 3. Duplicate Handling

# Count duplicate rows
print("\nDuplicate Rows:")
print(df.duplicated().sum())

# Remove duplicate rows
df = df.drop_duplicates()

# Display shape after removing duplicates
print("\nShape After Removing Duplicates:")
print(df.shape)


# 4. Outlier Detection Using IQR

# Select numerical columns
numerical_columns = df.select_dtypes(include="number").columns

for column in numerical_columns:

    Q1 = df[column].quantile(0.25)
    Q3 = df[column].quantile(0.75)

    IQR = Q3 - Q1

    lower_limit = Q1 - 1.5 * IQR
    upper_limit = Q3 + 1.5 * IQR

    outliers = df[
        (df[column] < lower_limit) |
        (df[column] > upper_limit)
    ]

    print(f"\nOutliers in {column}:")
    print(len(outliers))


# 5. Boxplot

plt.figure(figsize=(12, 6))

df[numerical_columns].boxplot()

plt.title("Outlier Detection Using Boxplot")
plt.xticks(rotation=45)
plt.show()


# 6. Scatter Plot

# Age vs Fare Scatter Plot

plt.figure(figsize=(8, 5))

plt.scatter(df["Age"], df["Fare"])

plt.title("Age vs Fare Scatter Plot")
plt.xlabel("Age")
plt.ylabel("Fare")

plt.show()


# 7. Display Age Column

print("\nAge Column:")
print(df["Age"])


# 8. Missing Values Treatment

# Replace missing numerical values with Mean
for column in df.select_dtypes(include="number").columns:

    df[column] = df[column].fillna(df[column].mean())


# Replace missing categorical values with Mode
for column in df.select_dtypes(include=["object", "category"]).columns:

    if df[column].isnull().any():

        df[column] = df[column].fillna(df[column].mode()[0])


# Check missing values after treatment
print("\nMissing Values After Treatment:")
print(df.isnull().sum())


# 9. Encoding

# Create LabelEncoder object
le = LabelEncoder()

# Convert Sex column into numbers
df["Sex"] = le.fit_transform(df["Sex"])


# 10. Convert Datatype

# Convert Survived column to integer
df["Survived"] = df["Survived"].astype(int)


# 11. Features and Labels

# Select input features
X = df[["Age", "Pclass", "Sex", "Fare", "Parch"]]

# Select target column
y = df["Survived"]


# 12. Train-Test Split

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42
)


# 13. Feature Scaling

scaler = MinMaxScaler(feature_range=(-1, 1))

# Fit on training data
X_train[["Age", "Parch", "Fare"]] = scaler.fit_transform(
    X_train[["Age", "Parch", "Fare"]]
)

# Transform testing data
X_test[["Age", "Parch", "Fare"]] = scaler.transform(
    X_test[["Age", "Parch", "Fare"]]
)


# 14. Save Processed Dataset

df.to_csv("dates.csv", index=False)


# 15. Save X_train, X_test, y_train, y_test

X_train.to_csv("X_train.csv", index=False)

X_test.to_csv("X_test.csv", index=False)

y_train.to_csv("y_train.csv", index=False)

y_test.to_csv("y_test.csv", index=False)


# 16. Display Complete File Paths

print("\nSaved Files Location:")

print("Processed Dataset:", os.path.abspath("dates.csv"))

print("X_train:", os.path.abspath("X_train.csv"))

print("X_test:", os.path.abspath("X_test.csv"))

print("y_train:", os.path.abspath("y_train.csv"))

print("y_test:", os.path.abspath("y_test.csv"))


# Final Message

print("\nData Preprocessing Completed Successfully!")
