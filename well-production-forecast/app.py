import streamlit as st
import pandas as pd
from databricks.sdk import WorkspaceClient
import plotly.graph_objects as go
from datetime import datetime, timedelta

st.set_page_config(page_title="Well Production Forecast", layout="wide")

st.title("Well Production: Historical & Forecast")
st.markdown("Compare historical monthly production with 180-day forecasts")

@st.cache_resource
def get_client():
    return WorkspaceClient()

client = get_client()

def run_query(sql_query):
    result = client.statement_execution.execute_statement(
        statement=sql_query,
        warehouse_id="c10368c2f85448cb"
    )
    if result.result and result.result.data_array:
        columns = [col.name for col in result.manifest.schema.columns]
        rows = []
        for row in result.result.data_array:
            row_data = []
            for col in row.values:
                if col.str_value is not None:
                    row_data.append(col.str_value)
                elif col.long_value is not None:
                    row_data.append(col.long_value)
                elif col.double_value is not None:
                    row_data.append(col.double_value)
                else:
                    row_data.append(None)
            rows.append(row_data)
        return pd.DataFrame(rows, columns=columns)
    return pd.DataFrame()

@st.cache_data
def load_wells():
    query = """
    SELECT well_id, well_name 
    FROM istm637_mhaywood.oilgas.dim_well 
    WHERE status = 'Producing'
    ORDER BY well_name
    """
    return run_query(query)

wells_df = load_wells()

if wells_df.empty:
    st.error("No producing wells found in dim_well table")
    st.stop()

well_options = {f"{row['well_name']} ({row['well_id']})": row['well_id'] 
                for _, row in wells_df.iterrows()}

selected_display = st.selectbox(
    "Select a well:",
    options=list(well_options.keys()),
    index=0
)
selected_well_id = well_options[selected_display]

@st.cache_data
def load_history(well_id):
    query = f"""
    SELECT DATE_TRUNC('MONTH', d.calendar_date) AS month, 
           SUM(f.oil_bbl) AS oil_bbl 
    FROM istm637_mhaywood.oilgas.fact_production f
    JOIN istm637_mhaywood.oilgas.dim_date d ON f.date_id = d.date_id
    WHERE f.well_id = '{well_id}'
    GROUP BY DATE_TRUNC('MONTH', d.calendar_date)
    ORDER BY month
    """
    df = run_query(query)
    if not df.empty:
        df['month'] = pd.to_datetime(df['month'])
        df['oil_bbl'] = pd.to_numeric(df['oil_bbl'])
    return df

@st.cache_data
def load_forecast(well_id):
    query = f"""
    SELECT day_ahead, predicted_oil_bbl 
    FROM istm637_mhaywood.oilgas.well_forecast 
    WHERE well_id = '{well_id}'
    ORDER BY day_ahead
    """
    df = run_query(query)
    if not df.empty:
        df['day_ahead'] = pd.to_numeric(df['day_ahead'])
        df['predicted_oil_bbl'] = pd.to_numeric(df['predicted_oil_bbl'])
    return df

hist_df = load_history(selected_well_id)
forecast_df = load_forecast(selected_well_id)

if hist_df.empty and forecast_df.empty:
    st.warning(f"No data found for well {selected_well_id}")
    st.stop()

if not hist_df.empty and not forecast_df.empty:
    last_hist_date = hist_df['month'].max()
    forecast_df['date'] = forecast_df['day_ahead'].apply(
        lambda x: last_hist_date + timedelta(days=int(x))
    )
elif not forecast_df.empty:
    today = datetime.now()
    forecast_df['date'] = forecast_df['day_ahead'].apply(
        lambda x: today + timedelta(days=int(x))
    )

fig = go.Figure()

if not hist_df.empty:
    fig.add_trace(go.Scatter(
        x=hist_df['month'],
        y=hist_df['oil_bbl'],
        mode='lines+markers',
        name='Historical (Monthly)',
        line=dict(color='#1f77b4', width=2),
        marker=dict(size=6)
    ))

if not forecast_df.empty:
    fig.add_trace(go.Scatter(
        x=forecast_df['date'],
        y=forecast_df['predicted_oil_bbl'],
        mode='lines',
        name='Forecast (180-day)',
        line=dict(color='#ff7f0e', width=2, dash='dash')
    ))

fig.update_layout(
    title=f"Production for {selected_display}",
    xaxis_title="Date",
    yaxis_title="Oil Production (BBL)",
    hovermode='x unified',
    height=500,
    showlegend=True,
    legend=dict(x=0.02, y=0.98, bgcolor='rgba(255,255,255,0.8)'))

st.plotly_chart(fig, use_container_width=True)

col1, col2, col3 = st.columns(3)

with col1:
    if not hist_df.empty:
        total_hist = hist_df['oil_bbl'].sum()
        st.metric("Total Historical", f"{total_hist:,.0f} BBL")
    else:
        st.metric("Total Historical", "N/A")

with col2:
    if not forecast_df.empty:
        total_forecast = forecast_df['predicted_oil_bbl'].sum()
        st.metric("180-Day Forecast", f"{total_forecast:,.0f} BBL")
    else:
        st.metric("180-Day Forecast", "N/A")

with col3:
    if not hist_df.empty:
        avg_monthly = hist_df['oil_bbl'].mean()
        st.metric("Avg Monthly (Historical)", f"{avg_monthly:,.0f} BBL")
    else:
        st.metric("Avg Monthly (Historical)", "N/A")
