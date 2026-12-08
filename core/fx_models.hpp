#pragma once

// Marked consolidation and fixed-quantity attribution. The host binds source
// clocks and frozen account receipts; all conversion and P&L arithmetic is here.
namespace ql_fx {
using Rates=std::map<std::string,double>;
constexpr double max_scalar=1e15,max_local=1e20,max_value=1e24;
inline void keys(const Value& v,std::initializer_list<const char*> allowed,const std::string& label){
    require(v.kind==Value::Object,label+" must be an object");
    for(const auto& [key,item]:v.o){(void)item;bool found=false;for(const auto* name:allowed)if(key==name){found=true;break;}require(found,label+" has unknown field: "+key);}
}
inline bool supported(const std::string& c){return c=="CAD"||c=="USD"||c=="EUR"||c=="GBP"||c=="JPY"||c=="CHF"||c=="AUD"||c=="NZD";}
inline std::string currency(const Value& p,const std::string& key,const std::string& fallback=""){
    auto c=string(p,key,fallback);require(supported(c),key+" must be a supported currency");return c;
}
inline std::string identifier(const Value& p,const std::string& key,size_t limit=80){
    const auto id=string(p,key,"");require(!id.empty()&&id.size()<=limit,key+" has an invalid identifier length");
    for(char c:id)require((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||c=='_'||c=='.'||c=='/'||c==':'||c=='-',key+" must be an explicit case-sensitive identifier");return id;
}
inline double nonnegative(const Value& v,const std::string& label,double limit=max_scalar){
    require(v.kind==Value::Number&&std::isfinite(v.n)&&v.n>=0&&v.n<=limit,label+" must be finite and lie in [0,"+std::to_string(limit)+"]");return v.n;
}
inline double bounded(double x,const std::string& label,double limit=max_value){require(std::isfinite(x)&&std::abs(x)<=limit,label+" exceeds supported numerical scale");return x;}
struct Sum {double value=0,correction=0;void add(double x){const double y=x-correction,t=value+y;correction=(t-value)-y;value=t;bounded(value,"Aggregate value");}};
inline double tolerance(double scale){return 128*std::numeric_limits<double>::epsilon()*std::max(1.,std::abs(scale));}
inline Rates rates(const Value& v,const std::string& quote,const std::string& reporting,const std::string& label){
    require(v.kind==Value::Object&&v.o.size()<=8,label+" must be an object of at most 8 supported currency rates");Rates out;
    for(const auto& [c,item]:v.o){require(supported(c),label+" has unsupported currency: "+c);require(item.kind==Value::Number&&std::isfinite(item.n)&&item.n>=1e-12&&item.n<=1e12,label+" rates must lie in [1e-12,1e12]");out[c]=item.n;}
    require(out.count(quote)&&out.at(quote)==1,label+" must contain quote_currency with rate exactly 1");require(out.count(reporting),label+" lacks reporting_currency");return out;
}
inline double cross(const Rates& r,const std::string& c,const std::string& reporting){
    require(r.count(c),"Missing FX rate for currency: "+c);const double f=r.at(c)/r.at(reporting);require(std::isfinite(f)&&f>=1e-12&&f<=1e12,"Reporting cross rate outside [1e-12,1e12]");return f;
}
struct Exposure {Sum cash,positions,equity,base;};

inline Value currency_consolidation(const Value& p){
    keys(p,{"reporting_currency","quote_currency","fx_rates","accounts","scenarios"},"currency_consolidation");
    const auto reporting=currency(p,"reporting_currency","CAD"),quote=currency(p,"quote_currency","CAD");const auto fx=rates(p.at("fx_rates"),quote,reporting,"fx_rates");
    const auto& accounts=p.at("accounts");require(accounts.kind==Value::Array&&accounts.a.size()<=100,"accounts must contain at most 100 accounts");
    Value account_rows=Value::array(),position_rows=Value::array();Rates seen;std::map<std::string,Exposure> exposures;Sum total_cash,total_positions,total_equity;
    for(const auto& account:accounts.a){
        keys(account,{"id","currency","cash","positions"},"account");const auto id=identifier(account,"id"),c=currency(account,"currency");require(!seen.count(id),"Duplicate account id: "+id);seen[id]=1;
        const double cash=nonnegative(account.at("cash"),"account cash"),f=cross(fx,c,reporting);const auto& positions=account.at("positions");require(positions.kind==Value::Array&&positions.a.size()<=200,"Each account supports at most 200 positions");Sum local_positions;Rates instruments;
        for(const auto& position:positions.a){
            keys(position,{"instrument_id","market_value"},"position");const auto instrument=identifier(position,"instrument_id");require(!instruments.count(instrument),"Duplicate instrument within account: "+instrument);instruments[instrument]=1;
            const double mv=nonnegative(position.at("market_value"),"position market_value"),base=bounded(mv*f,"Converted position value");local_positions.add(mv);
            Value row=Value::object();row["account_id"]=id;row["instrument_id"]=instrument;row["currency"]=c;row["market_value_local"]=mv;row["market_value_base"]=base;position_rows.a.push_back(row);
        }
        const double local_equity=bounded(cash+local_positions.value,"Local account equity",max_local),cash_base=bounded(cash*f,"Converted cash"),positions_base=bounded(local_positions.value*f,"Converted positions"),equity_base=bounded(local_equity*f,"Converted account equity");
        Value row=Value::object();row["id"]=id;row["currency"]=c;row["cash_local"]=cash;row["positions_local"]=local_positions.value;row["equity_local"]=local_equity;row["fx_rate"]=f;row["cash_base"]=cash_base;row["positions_base"]=positions_base;row["equity_base"]=equity_base;account_rows.a.push_back(row);
        total_cash.add(cash_base);total_positions.add(positions_base);total_equity.add(equity_base);auto& e=exposures[c];e.cash.add(cash);e.positions.add(local_positions.value);e.equity.add(local_equity);e.base.add(equity_base);
    }
    Value currency_rows=Value::array();Sum exposed;
    for(const auto& [c,e]:exposures){Value row=Value::object();row["currency"]=c;row["fx_rate"]=cross(fx,c,reporting);row["cash_local"]=e.cash.value;row["positions_local"]=e.positions.value;row["equity_local"]=e.equity.value;row["equity_base"]=e.base.value;row["weight"]=total_equity.value>0?Value(e.base.value/total_equity.value):Value();row["fx_delta_base"]=c==reporting?0:e.base.value;currency_rows.a.push_back(row);exposed.add(e.base.value);}
    Value scenario_rows=Value::array();double max_scenario_residual=0;Rates scenario_ids;
    if(p.has("scenarios")){
        const auto& scenarios=p.at("scenarios");require(scenarios.kind==Value::Array&&scenarios.a.size()<=100,"scenarios must contain at most 100 entries");
        for(const auto& scenario:scenarios.a){keys(scenario,{"id","shocks"},"scenario");const auto id=identifier(scenario,"id");require(!scenario_ids.count(id),"Duplicate scenario id: "+id);scenario_ids[id]=1;const auto& shocks=scenario.at("shocks");require(shocks.kind==Value::Object&&shocks.o.size()<=8,"Scenario shocks must be a currency map");Rates changes;
            for(const auto& [c,item]:shocks.o){require(supported(c)&&fx.count(c),"Scenario currency needs a supplied supported FX rate: "+c);require(item.kind==Value::Number&&std::isfinite(item.n)&&item.n>-1&&item.n<=10,"Scenario shocks must lie in (-1,10]");require(c!=reporting||item.n==0,"Reporting-currency shock must be zero");changes[c]=item.n;}
            Sum stressed,impact;for(const auto& [c,e]:exposures){const double shock=changes.count(c)?changes.at(c):0;stressed.add(bounded(e.base.value*(1+shock),"Stressed exposure"));impact.add(bounded(e.base.value*shock,"Scenario P&L"));}
            const double pnl=bounded(stressed.value-total_equity.value,"Scenario P&L"),residual=pnl-impact.value;max_scenario_residual=std::max(max_scenario_residual,std::abs(residual));require(std::abs(residual)<=tolerance(stressed.value+total_equity.value+std::abs(impact.value)),"Scenario reconciliation failed");
            Value row=Value::object();row["id"]=id;row["equity"]=stressed.value;row["pnl"]=pnl;row["return"]=total_equity.value>0?Value(pnl/total_equity.value):Value();scenario_rows.a.push_back(row);
        }
    }
    const double residual=total_equity.value-total_cash.value-total_positions.value,exposure_residual=total_equity.value-exposed.value,tol=tolerance(2*total_equity.value);require(std::abs(residual)<=tol&&std::abs(exposure_residual)<=tol,"Consolidation reconciliation failed");
    Value reconciliation=Value::object();reconciliation["residual"]=residual;reconciliation["exposure_residual"]=exposure_residual;reconciliation["max_scenario_residual"]=max_scenario_residual;reconciliation["tolerance"]=tol;reconciliation["passed"]=true;
    Value out=Value::object();out["reporting_currency"]=reporting;out["quote_currency"]=quote;out["equity"]=total_equity.value;out["cash"]=total_cash.value;out["position_value"]=total_positions.value;out["accounts"]=account_rows;out["positions"]=position_rows;out["currency_exposures"]=currency_rows;out["scenarios"]=scenario_rows;out["reconciliation"]=reconciliation;out["accepted"]=true;out["converged"]=true;return out;
}

inline Value fx_attribution(const Value& p){
    keys(p,{"reporting_currency","quote_currency","fx_start","fx_end","holdings"},"fx_attribution");const auto reporting=currency(p,"reporting_currency","CAD"),quote=currency(p,"quote_currency","CAD");const auto start=rates(p.at("fx_start"),quote,reporting,"fx_start"),end=rates(p.at("fx_end"),quote,reporting,"fx_end");require(start.size()==end.size(),"Attribution FX coverage must match at both endpoints");for(const auto& [c,f]:start){(void)f;require(end.count(c),"Attribution FX coverage must match at both endpoints");}
    const auto& holdings=p.at("holdings");require(holdings.kind==Value::Array&&holdings.a.size()<=20100,"holdings must contain at most 20100 fixed-quantity entries");Rates seen;Value positions=Value::array();Sum equity_start,equity_end,total_pnl,asset_pnl,fx_pnl,interaction_pnl;double max_position_residual=0;
    for(const auto& holding:holdings.a){
        keys(holding,{"id","currency","quantity","price_start","price_end"},"holding");const auto id=identifier(holding,"id",200),c=currency(holding,"currency");require(!seen.count(id),"Duplicate holding id: "+id);seen[id]=1;const double q=nonnegative(holding.at("quantity"),"quantity"),p0=nonnegative(holding.at("price_start"),"price_start"),p1=nonnegative(holding.at("price_end"),"price_end"),f0=cross(start,c,reporting),f1=cross(end,c,reporting);
        bounded(q*p0,"Local start holding value",max_local);bounded(q*p1,"Local end holding value",max_local);const double v0=bounded(q*p0*f0,"Start holding value"),v1=bounded(q*p1*f1,"End holding value"),dp=p1-p0,df=f1-f0;
        const double asset=bounded(q*dp*f0,"Asset P&L"),fx=bounded(q*p0*df,"FX P&L"),interaction=bounded(q*dp*df,"Interaction P&L"),total=bounded(v1-v0,"Holding P&L");Sum explained;explained.add(asset);explained.add(fx);explained.add(interaction);const double residual=total-explained.value;max_position_residual=std::max(max_position_residual,std::abs(residual));require(std::abs(residual)<=tolerance(v0+v1+std::abs(asset)+std::abs(fx)+std::abs(interaction)),"Holding attribution reconciliation failed");
        Value row=Value::object();row["id"]=id;row["currency"]=c;row["quantity"]=q;row["price_start"]=p0;row["price_end"]=p1;row["fx_start"]=f0;row["fx_end"]=f1;row["value_start"]=v0;row["value_end"]=v1;row["total_pnl"]=total;row["asset_pnl"]=asset;row["fx_pnl"]=fx;row["interaction_pnl"]=interaction;positions.a.push_back(row);
        equity_start.add(v0);equity_end.add(v1);total_pnl.add(total);asset_pnl.add(asset);fx_pnl.add(fx);interaction_pnl.add(interaction);
    }
    Sum explained;explained.add(asset_pnl.value);explained.add(fx_pnl.value);explained.add(interaction_pnl.value);const double residual=total_pnl.value-explained.value,equity_residual=equity_end.value-equity_start.value-total_pnl.value,tol=tolerance(equity_start.value+equity_end.value+std::abs(asset_pnl.value)+std::abs(fx_pnl.value)+std::abs(interaction_pnl.value));require(std::abs(residual)<=tol&&std::abs(equity_residual)<=tol,"Aggregate attribution reconciliation failed");
    Value reconciliation=Value::object();reconciliation["explained_pnl"]=explained.value;reconciliation["residual"]=residual;reconciliation["equity_residual"]=equity_residual;reconciliation["max_position_residual"]=max_position_residual;reconciliation["tolerance"]=tol;reconciliation["passed"]=true;
    Value out=Value::object();out["reporting_currency"]=reporting;out["quote_currency"]=quote;out["equity_start"]=equity_start.value;out["equity_end"]=equity_end.value;out["total_pnl"]=total_pnl.value;out["asset_pnl"]=asset_pnl.value;out["fx_pnl"]=fx_pnl.value;out["interaction_pnl"]=interaction_pnl.value;out["positions"]=positions;out["reconciliation"]=reconciliation;out["accepted"]=true;out["converged"]=true;return out;
}
} // namespace ql_fx
