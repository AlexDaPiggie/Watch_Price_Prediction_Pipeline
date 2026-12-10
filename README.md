# Watch Price Prediction Pipeline 

## Watch Map demo

Search for a watch, compare nearby references, and inspect asking prices or source-linked historical records by dial variant. The [Watch Map guide](docs/WATCH_MAP.md) has the local demo commands, data provenance, and held-out pricing results. The original Extra Trees pipeline is described below.

## Overview

### Performance
This project builds a end-to-end Machine Learning pipeline for predicting Swiss Watch prices. It prepares cleaned train and test sets, then loads/trains a fine-tuned Extra Trees regression pipeline. The final model achieves a reasonable performance on the test set: 

| Metric | Result | Meaning |
| :--- | ---: | :--- |
| R2 on log price | 0.942 | Explains about 94% of price variation. |
| MAE in dollars | $4,395 | Average dollar error. |
| MAPE | 22.1% | Predictions are off by about 22% on average. |

## Commands:
### **Run the pipline with `python main.py`  &  Download requirements with pip install -r requirements.txt**
#
<p align = 'left'>
  <img src = 'Images_GIF/Run_pipeline.gif' width = 70% alt = 'GIF video'>
</p>
(The video is sped up 20 times, showing how long it takes just for loading (not training))

#
**NOTICE**:
* The pipeline takes a long time to train model on the first run
* If you don't have Kaggle API to fetch Watches.csv, **DOWNLOAD** [Watches.csv](https://www.kaggle.com/datasets/philmorekoung11/luxury-watch-listings) in the Workspace and **name it Watches.csv**.

### Project Structure 
```text
Watch Price Pipeline
|
|-- Main Pipeline
|   |-- main.py
|   |-- Data_Cleaning.py
|   |-- Modeling.py
|
|-- Notebooks
|   |-- Cleaning_Experiment.ipynb  - Cleaning approach experiments
|   |-- EDA.ipynb                  - Exploratory data analysis
|   |-- Linear_Modeling.ipynb      - Linear model experiments
|   |-- Tree_Modeling.ipynb        - Non-linear model experiments
```

## Pipeline flow

```mermaid
flowchart TD
    raw["Watches.csv"]
    cleaning["Data_Cleaning.py"]

    clean_data["Clean base features <br/> 'price, brand,...,size'"]
    split["Split data<br/>create train/test set"]
    cleaned_files["Create .csv files<br/>Watches_train_cleaned.csv<br/>Watches_test_cleaned.csv"]

    modeling["Modeling.py"]

    engineer["Engineer features"]
    train["Train model"]
    test["Test model"]

    save["Final output<br/>saved pipeline + metrics"]

    raw --> cleaning

    cleaning --> clean_data
    cleaning --> split
    cleaning --> cleaned_files

    clean_data --> modeling
    split --> modeling
    cleaned_files --> modeling

    modeling --> engineer
    modeling --> train
    modeling --> test

    engineer --> save
    train --> save
    test --> save
```

## Input data
The project uses the input data from Kaggle dataset [Luxury Watch Listings](https://www.kaggle.com/datasets/philmorekoung11/luxury-watch-listings). The dataset requires significant preprocessing (cleaning & fitting) because many important fields has a great portion of missing values. Price - target value is highly skewed. The median watch price is about `$19k`, while the most expensive price is
about `$9M`


| Feature | Description | # of Missing values| % of Missing values |
| :--- | :--- | ---: | ---: |
| `name` | Full listing title, e.g. `Rolex Submariner Date`. | 72,585 | 25.51% |
| `price` | Listed watch price. | 406 | 0.14% |
| `brand` | Watch manufacturer, e.g. `Rolex`. | 131 | 0.05% |
| `model` | Watch model or collection, e.g. `Submariner`. | 30,466 | 10.71% |
| `ref` | Reference number, e.g. `126610LN`. | 43,152 | 15.17% |
| `yop` | Year of production, e.g. `2021`. | 134 | 0.05% |
| `mvmt` | Movement type, e.g. `Automatic`. | 196,685 | 69.14% |
| `casem` | Case material, e.g. `Steel`. | 164,271 | 57.74% |
| `bracem` | Bracelet material, e.g. `Steel`. | 174,896 | 61.48% |
| `cond` | Watch condition, e.g. `Very good`. | 75,987 | 26.71% |
| `size` | Case size text, e.g. `40 mm`. | 23,597 | 8.29% |
| `sex` | Intended gender category, e.g. `Men's watch/Unisex`. | 95,805 | 33.68% |
| `condition` | Original condition field. | 212,922 | 74.84% |

## Data Cleaning
[`Data_Cleaning.py`](Data_Cleaning.py) does the first phase of the pipeline, which is cleaning  the input data. The logics are derived from experiments in the notebook [`Cleaning_Experiment.ipynb`](Cleaning_Experiment.ipynb). 


The cleaning logics involve: 
* Grouping techinques to summarize & impute missing values (nan)
* Flagging techinuqes to extract important keywords

**See the notebook [`Cleaning_Experiment.ipynb`](Cleaning_Experiment.ipynb) for more details**

## Modeling

[`Modeling.py`](Modeling.py) uses the cleaned train and test sets created from [`Data_Cleaning.py`](Data_Cleaning.py). The final model is a fine-tuned Extra Trees Regressor wrapped in a scikit-learn pipeline. This helps handle feature engineering, encoding, training, evaluation, and model saving.

**See the notebook [`Tree_Modeling.ipynb`](Tree_Modeling.ipynb) for more details**

## Key info from EDA (Explonatory Data Analysis)

Log Transformation make the signal of the `price` feature much more vivid. See the notebook [`EDA.ipynb`](EDA.ipynb) for more details.

<p align = 'center'>
  <img src = 'Images_GIF/Original_Price.png' width = 45% alt = "Original">
  <img src = 'Images_GIF/Log_Transformed_Price.png' width = 45% alt = "Log transformed">
</p>

`watch_age` and `case_size_mm` do not have a direct relationship with `log_price`. Many watches with different year of production and case size still have the same size:

<p align='center'>
  <img src = 'Images_GIF/Watch_Age_Distribution.png' width = '48%' alt = 'Watchage vs price'>
  <img src = 'Images_GIF/Case_Size_Distribution.png' width = '48%' alt = 'casesize vs price'>
</p>

Brand and Models are the strong features driving the price:

<p align='center'>
  <img src = 'Images_GIF/Brand_price.png' width = '48%' alt = 'Model vs price'>
  <img src = 'Images_GIF/Model_price.png' width = '48%' alt = 'Brand vs price'>
</p>

**Further Analysis is described in the notebook [`EDA.ipynb`](EDA.ipynb)**
    
## Feature Engineering

The engineered features is created as below. View  the notebook [`Tree_Modeling.ipynb`](Tree_Modeling.ipynb) for the detailed process.

```mermaid
flowchart LR
  root["Base Features"]

  age["'yop' - Year of Production"]
  size["Flagging Case size - 'size'"]
  name["Listing 'name'"]
  ref["Flagging 'reference'"]

  combo["Combined categories"]
  freq["Frequency encoding"]
  target["Target mean encoding"]
  cat["Categorical encoding"]

  root --> combo
  root --> freq
  root --> target
  root --> cat

  combo --> combo_keys["'brand_model_key'<br/>'model_ref_key'"]
  freq --> freq_features["'model_frequency'<br/>'ref_frequency'<br/>'brand_model_frequency'<br/>'model_ref_frequency'"]
  target --> target_features["'brand_model_target_mean'<br/>'model_target_mean'<br/>'ref_target_mean'"]
  cat --> cat_features["'brand', 'mvmt', 'casem', 'bracem', 'cond'"]  

  root --> age
  root --> size
  root --> name
  root --> ref

  age --> watch_age["'watch_age' = 2024 - 'yop'"]

  size --> size_missing["'case_size_missing'<br/>flagging nan values"]
  size --> size_female["'case_size_x_female'<br/>flagging female"]
  size --> age_size["'age_x_case_size'<br/>Combining age & case size"]

  name --> name_stats["'name_char_len' <br/>'name_word_count'<br/> 'name_count_digit'"]
  name --> name_flags["'name_has_year'<br/> 'name_has_(kw)'"]

  ref --> ref_stats["'ref_char_length'<br/>'ref_digit_count'<br/>'ref_word_count'"]
  ref --> ref_flags["'ref_has_slash'<br/>'ref_has_dash'<br/>'ref_has_dot'"]
```

## Model Selection
### Linear Models (See [`Linear_Modeling.ipynb`](Linear_Modeling.ipynb) for more details)
Ridge Regression was used as the linear baseline because it is stable with many encoded features and uses L2 regularization to reduce overfitting.


**Peformance on Validation set:**
| Model | RMSE log | MAE dollars | RMSE dollars | R² log |
| :--- | ---: | ---: | ---: | ---: |
| Ridge | 0.363 | $5,326 | $66,540 | 0.925 |
| Linear SVR | 0.371 | $5,125 | $66,912 | 0.922 |
| ElasticNet | 0.393 | $5,988 | $68,471 | 0.913 |
| SGD Huber | 0.587 | $9,124 | $75,476 | 0.805 |

#

### Non-Linear Models (See more details in [`Tree_Modeling.ipynb`](Tree_Modeling.ipynb))
HistGradientBoostingRegressor was used as the first non-linear baseline because it can learn feature interactions such as brand × model, condition × model, and material × brand.


**Peformance on Validation set:**
|Model |RMSE log |MAE dollars |RMSE dollars |R² log|
|:--- |---: |---: |---: |---:|
|Extra Trees |0.326 |$4,694 |$67,125 |0.940 |
|Random Forest |0.341 |$5,184 |$66,520 |0.934 |
|Hist Gradient Boosting |0.365 |$6,123 |$65,500 |0.924 |

#


**As can be seen, Extra Trees and Random Forest outperformed the other models on most metrics**

#

## Hyperparameter Tuning 
The project uses Optuna Framework to fine-tune hyperparameters of Extra Trees model. 


**Code:**
<p align = 'left'>
  <img src = 'Images_GIF/Hyperparameter_Tuning.png' width = 70% alt = 'hyper'>
</p>

#

The performance of the fine-tuned version improved slighly on validation set:

```text
'rmse_log': 0.32563894526069087
'mae_dollars': 4686.013778271804
'rmse_dollars': 66581.35564151255
'r2_log': 0.9399490035775266
```

(See the notebook [`Tree_Modeling.ipynb`](Tree_Modeling.ipynb) for more details)

**The logic in [Tree_Modeling.ipynb](Tree_Modeling.ipynb) is converted to [Modeling.py](Modeling.py), finishing the second phase of the pipeline**

---

## Authors
- **Phong Nguyen (Alex)**
- GitHub: [@AlexDaPiggie](https://github.com/AlexDaPiggie)
- LinkedIn: [Hoai Phong Nguyen](https://www.linkedin.com/in/hoai-phong-nguyen-9367a4384/)
- Portfolio: [Phong Nguyen](https://phongnguyen.vercel.app/)

