import pandas as pd
import sqlite3
import os
from flask import Flask, render_template, request, redirect

app = Flask(__name__)
DATABASE = 'skill_matrix.db'

REQUIRED_COLUMNS = ['emp_id', 'name', 'category', 'skill', 'current_comp', 'required_comp']

COLUMN_VARIANTS = {
    'emp_id': ['emp_id', 'employee_id', 'id', 'empid'],
    'name': ['name', 'full_name', 'employee_name'],
    'category': ['category', 'employee_type', 'role'],
    'skill': ['skill', 'skill_name', 'competency'],
    'current_comp': ['current_comp', 'current_competency', 'current'],
    'required_comp': ['required_comp', 'required_competency', 'required']
}


def calculate_training_calendar(category, gap):
    if gap <= 0:
        return 'No Training Needed'
    category = str(category).lower()
    if category == 'employee':
        return 'Annual CRT / OJT'
    elif category == 'trainee':
        return 'Intensive OJT'
    elif category == 'tech outside':
        return 'External CRT'
    return 'To Be Decided'


def find_header_row(df, max_rows=50):
    for i in range(min(max_rows, len(df))):
        row = df.iloc[i].astype(str).str.strip().str.lower().str.replace(' ', '_').str.replace('\u200b', '')
        matches = 0
        for variants in COLUMN_VARIANTS.values():
            if any(v in row.tolist() for v in variants):
                matches += 1
        if matches >= 3:
            df.columns = row
            df = df.iloc[i + 1:].reset_index(drop=True)
            return df
    return df


def map_columns(df):
    col_map = {}
    normalized_cols = [str(c).strip().lower().replace(' ', '_').replace('\u200b', '') for c in df.columns]
    df.columns = normalized_cols
    for standard_col, variants in COLUMN_VARIANTS.items():
        for variant in variants:
            if variant in normalized_cols:
                col_map[variant] = standard_col
                break
    df.rename(columns=col_map, inplace=True)
    return df


@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        file = request.files['file']
        if file:
            filepath = os.path.join('uploads', file.filename)
            os.makedirs('uploads', exist_ok=True)
            file.save(filepath)

            try:
                if not filepath.endswith(('.xls', '.xlsx')):
                    return "Unsupported file format. Please upload a .xlsx file."

                raw_df = pd.read_excel(filepath, header=None, engine='openpyxl')
                df = find_header_row(raw_df, max_rows=50)
                df = map_columns(df)

                missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
                if missing_cols:
                    return f"Error: Missing columns: {', '.join(missing_cols)}"

                df['current_comp'] = pd.to_numeric(df['current_comp'], errors='coerce')
                df['required_comp'] = pd.to_numeric(df['required_comp'], errors='coerce')
                df['skill_gap'] = df['required_comp'] - df['current_comp']
                df['training_calendar'] = df.apply(
                    lambda row: calculate_training_calendar(row['category'], row['skill_gap']), axis=1
                )
                df['assessment'] = 'Pending'

                conn = sqlite3.connect(DATABASE)
                df.to_sql('matrix', conn, if_exists='replace', index=False)
                conn.close()

                return redirect('/matrix')

            except Exception as e:
                return f"Error processing file: {str(e)}"

    return render_template('index.html')


@app.route('/dashboard')
def dashboard():
    conn = sqlite3.connect(DATABASE)
    df = pd.read_sql('SELECT * FROM matrix', conn)
    conn.close()

    total_employees = df['emp_id'].nunique()
    total_trainings = len(df)
    skill_gaps = df.groupby('skill')['skill_gap'].mean().sort_values(ascending=False).head(5).reset_index()

    return render_template('dashboard.html',
                           total_employees=total_employees,
                           total_trainings=total_trainings,
                           skill_gaps=skill_gaps.to_dict(orient='records'))


@app.route('/matrix', methods=['GET', 'POST'])
def matrix():
    conn = sqlite3.connect(DATABASE)
    df = pd.read_sql('SELECT * FROM matrix', conn)
    conn.close()

    if request.method == 'POST':
        for key, value in request.form.items():
            emp_id, skill = key.split("||")
            conn = sqlite3.connect(DATABASE)
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE matrix SET assessment=? WHERE emp_id=? AND skill=?",
                (value, emp_id, skill)
            )
            conn.commit()
            conn.close()
        return redirect('/matrix')

    rows = df.to_dict(orient='records')
    return render_template('matrix.html', rows=rows, columns=df.columns)


@app.route('/summary')
def summary():
    conn = sqlite3.connect(DATABASE)
    df = pd.read_sql('SELECT * FROM matrix', conn)
    conn.close()

    summary_df = df.groupby(['emp_id', 'name']).size().reset_index(name='trainings_count')
    return render_template('summary.html',
                           tables=[summary_df.to_html(classes='data', index=False)],
                           df=summary_df)


@app.route('/assessment', methods=['POST'])
def assessment():
    emp_id = request.form['emp_id']
    skill = request.form['skill']
    assessment_value = request.form['assessment']

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE matrix SET assessment=? WHERE emp_id=? AND skill=?",
        (assessment_value, emp_id, skill)
    )
    conn.commit()
    conn.close()

    return redirect('/matrix')


@app.route('/export')
def export():
    conn = sqlite3.connect(DATABASE)
    df = pd.read_sql('SELECT * FROM matrix', conn)
    conn.close()

    export_path = os.path.join('output', 'final_matrix.xlsx')
    os.makedirs('output', exist_ok=True)
    df.to_excel(export_path, index=False)

    return f'Exported final matrix to {export_path}'


if __name__ == '__main__':
    app.run(debug=True)
