#pragma once
#include <set>

// Ordered cash/share wealth bridge. The host binds every committed valuation,
// its original ledger prefix, and the exact daily FX observation used there.
// This is additive money P&L attribution, not a linked percentage return.
namespace ql_fx_ledger {
using ql_fx::Sum;
using ql_fx::bounded;
using ql_fx::keys;
constexpr const char* category_names[]={"price_pnl","execution_pnl","fee_pnl","dividend_pnl","interest_pnl","split_roundoff_pnl","flow_roundoff_pnl"};
struct Totals {
    Sum equity_start,equity_end,gross,flows,local,fx,interaction,pnl;
    std::map<std::string,Sum> categories;
    size_t event_count=0;
    void components(double change,double flow,double local_pnl,double fx_pnl,double interaction_pnl){
        gross.add(change);flows.add(flow);local.add(local_pnl);fx.add(fx_pnl);interaction.add(interaction_pnl);
        Sum net;net.add(local_pnl);net.add(fx_pnl);net.add(interaction_pnl);pnl.add(net.value);++event_count;
    }
    void merge(const Totals& other){
        equity_start.add(other.equity_start.value);equity_end.add(other.equity_end.value);
        gross.add(other.gross.value);flows.add(other.flows.value);local.add(other.local.value);fx.add(other.fx.value);
        interaction.add(other.interaction.value);pnl.add(other.pnl.value);event_count+=other.event_count;
        for(const auto* name:category_names)categories[name].add(other.categories.count(name)?other.categories.at(name).value:0);
    }
    Value json() const {
        Value out=Value::object();out["equity_start"]=equity_start.value;out["equity_end"]=equity_end.value;
        out["gross_value_change"]=gross.value;out["net_external_flows"]=flows.value;out["local_pnl"]=local.value;
        out["fx_pnl"]=fx.value;out["interaction_pnl"]=interaction.value;out["total_pnl"]=pnl.value;
        out["event_count"]=static_cast<double>(event_count);
        for(const auto* name:category_names)out[name]=categories.count(name)?categories.at(name).value:0;
        return out;
    }
};
inline double scalar(const Value& value,const std::string& label){return bounded(ql_paper::scalar(value,label),label);}
inline Value event(const Value& source){
    require(source.kind==Value::Object,"Ledger events must be objects");Value copy=source;
    if(string(copy,"type","")=="mark")copy["record_history"]=true;
    return copy;
}
inline Value mark(const Value& prices){Value out=Value::object();out["type"]="mark";out["prices"]=prices;out["record_history"]=true;return out;}
inline Value paper_params(const std::string& currency,const Value& start,const Value& events,const Value& marks){
    Value out=Value::object();out["base_currency"]=currency;out["initial_cash"]=start.at("initial_cash");out["events"]=events;out["marks"]=marks;return out;
}
inline Value reconciliation(const Totals& totals,double max_event_residual=0){
    Sum explained;explained.add(totals.local.value);explained.add(totals.fx.value);explained.add(totals.interaction.value);
    Sum categories;for(const auto& [name,value]:totals.categories){(void)name;categories.add(value.value);}
    const double residual=totals.pnl.value-explained.value;
    const double wealth=totals.equity_end.value-totals.equity_start.value-totals.flows.value-totals.pnl.value;
    const double gross=totals.gross.value-totals.equity_end.value+totals.equity_start.value;
    const double local=totals.local.value-categories.value;
    const double scale=std::abs(totals.equity_start.value)+std::abs(totals.equity_end.value)+std::abs(totals.gross.value)+std::abs(totals.flows.value)+std::abs(totals.local.value)+std::abs(totals.fx.value)+std::abs(totals.interaction.value);
    const double tolerance=ql_fx::tolerance(scale)*std::max(1.,std::sqrt(static_cast<double>(totals.event_count)));
    require(std::abs(residual)<=tolerance&&std::abs(wealth)<=tolerance&&std::abs(gross)<=tolerance&&std::abs(local)<=tolerance,"Ledger FX attribution reconciliation failed");
    Value out=Value::object();out["passed"]=true;out["pnl_residual"]=residual;out["wealth_residual"]=wealth;out["gross_value_residual"]=gross;
    out["local_category_residual"]=local;out["max_event_residual"]=max_event_residual;out["tolerance"]=tolerance;return out;
}
inline Value fx_ledger_attribution(const Value& p){
    keys(p,{"reporting_currency","quote_currency","accounts"},"fx_ledger_attribution");
    const auto reporting=ql_fx::currency(p,"reporting_currency","CAD"),quote=ql_fx::currency(p,"quote_currency","CAD");
    const auto& accounts=p.at("accounts");require(accounts.kind==Value::Array&&!accounts.a.empty()&&accounts.a.size()<=20,"accounts must contain 1 to 20 accounts");
    Value account_rows=Value::array(),all_events=Value::array(),all_stages=Value::array();
    Totals aggregate;std::map<std::string,Totals> by_type;std::set<std::string> account_ids;size_t stage_budget=0,event_budget=0;double max_event_residual=0;
    for(const auto& account:accounts.a){
        keys(account,{"id","currency","start","start_fx","stages"},"ledger account");
        const auto id=ql_fx::identifier(account,"id"),currency=ql_fx::currency(account,"currency");
        require(account_ids.insert(id).second,"Duplicate ledger account ID");const auto& start=account.at("start");keys(start,{"initial_cash","events","marks"},"ledger start");
        const auto& prefix=start.at("events");require(prefix.kind==Value::Array,"Start events must be an array");
        const auto start_rates=ql_fx::rates(account.at("start_fx"),quote,reporting,"start_fx");const double start_fx=ql_fx::cross(start_rates,currency,reporting);
        const auto& stages=account.at("stages");require(stages.kind==Value::Array&&stages.a.size()<=500,"stages must contain at most 500 committed valuations");
        stage_budget+=stages.a.size();require(stage_budget<=500,"Selected accounts exceed 500 total stages");
        Value augmented=Value::array(),original=prefix;for(const auto& source:prefix.a)augmented.a.push_back(event(source));
        const size_t start_index=augmented.a.size();augmented.a.push_back(mark(start.at("marks")));
        std::vector<size_t> stage_begin,stage_end;std::vector<double> stage_fx;std::set<std::string> stage_ids;std::vector<std::string> ids;
        Value final_marks=start.at("marks");
        for(const auto& stage:stages.a){
            keys(stage,{"id","events","marks","fx_rates"},"ledger stage");const auto stage_id=ql_fx::identifier(stage,"id");require(stage_ids.insert(stage_id).second,"Duplicate stage ID within account");ids.push_back(stage_id);
            const auto rates=ql_fx::rates(stage.at("fx_rates"),quote,reporting,"stage fx_rates");
            require(rates.size()==start_rates.size(),"FX currency coverage must match the start valuation");for(const auto& [c,value]:start_rates){(void)value;require(rates.count(c),"FX currency coverage must match the start valuation");}
            stage_fx.push_back(ql_fx::cross(rates,currency,reporting));const auto& additions=stage.at("events");require(additions.kind==Value::Array,"Stage events must be an array");stage_begin.push_back(augmented.a.size());
            for(const auto& source:additions.a){augmented.a.push_back(event(source));original.a.push_back(source);}
            final_marks=stage.at("marks");augmented.a.push_back(mark(final_marks));stage_end.push_back(augmented.a.size());
        }
        event_budget+=augmented.a.size();require(event_budget<=20000,"Ledger FX attribution exceeds 20000 shadow events including valuation boundary marks");
        const auto native_start=ql_paper::paper_portfolio(paper_params(currency,start,prefix,start.at("marks")));
        const auto native_end=ql_paper::paper_portfolio(paper_params(currency,start,original,final_marks));
        const auto replay=ql_paper::paper_portfolio(paper_params(currency,start,augmented,final_marks));const auto& history=replay.at("unit_nav_history");
        require(history.a.size()==augmented.a.size()+2,"Complete native event history was not retained");
        const auto& initial_state=history.a.at(start_index+1);const double initial=scalar(initial_state.at("equity"),"Start equity"),end=scalar(replay.at("equity"),"End equity");
        const double local_tolerance=ql_paper::tolerance(initial+end);
        require(std::abs(initial-native_start.at("equity").n)<=local_tolerance&&std::abs(end-native_end.at("equity").n)<=local_tolerance&&std::abs(replay.at("cash").n-native_end.at("cash").n)<=local_tolerance,"Shadow valuation disagrees with original native paper endpoints");
        require(json::dump(replay.at("positions"))==json::dump(native_end.at("positions")),"Shadow holdings disagree with original native paper endpoint");
        Totals account_total;account_total.equity_start.add(bounded(initial*start_fx,"Converted start equity"));double previous_fx=start_fx;
        Value event_rows=Value::array(),stage_rows=Value::array();size_t original_index=prefix.a.size();double account_max_residual=0;
        for(size_t s=0;s<stages.a.size();++s){
            Totals stage_total;const double f1=stage_fx[s];const double stage_start=history.a.at(stage_begin[s]).at("equity").n;
            stage_total.equity_start.add(bounded(stage_start*previous_fx,"Stage start equity"));double stage_max_residual=0;
            for(size_t index=stage_begin[s];index<stage_end[s];++index){
                const bool boundary=index+1==stage_end[s];const auto& current=augmented.a[index];const auto type=boundary?std::string("boundary_mark"):string(current,"type","");
                const double before=scalar(history.a.at(index).at("equity"),"Pre-event equity"),after=scalar(history.a.at(index+1).at("equity"),"Post-event equity");
                const double flow=type=="external_flow"?scalar(current.at("amount"),"External flow"):0;
                const double local=bounded(after-before-flow,"Local event P&L",ql_fx::max_local),df=bounded(f1-previous_fx,"FX change");
                const double local_base=bounded(local*previous_fx,"Converted local P&L"),fx=bounded(before*df,"FX P&L"),interaction=bounded(local*df,"Interaction P&L"),converted_flow=bounded(flow*f1,"Converted flow");
                const double value_before=bounded(before*previous_fx,"Pre-event reporting equity"),value_after=bounded(after*f1,"Post-event reporting equity"),change=bounded(value_after-value_before,"Gross event value change");
                Sum explained;explained.add(local_base);explained.add(fx);explained.add(interaction);explained.add(converted_flow);const double residual=change-explained.value;
                const double tolerance=ql_fx::tolerance(std::abs(value_before)+std::abs(value_after)+std::abs(converted_flow)+std::abs(local_base)+std::abs(fx)+std::abs(interaction));
                require(std::abs(residual)<=tolerance,"Event FX wealth bridge did not reconcile");
                account_max_residual=std::max(account_max_residual,std::abs(residual));stage_max_residual=std::max(stage_max_residual,std::abs(residual));max_event_residual=std::max(max_event_residual,std::abs(residual));
                Totals item;item.components(change,converted_flow,local_base,fx,interaction);
                if(type=="fill"){
                    const double fee=number(current,"fee",0);item.categories["execution_pnl"].add(bounded((local+fee)*previous_fx,"Execution P&L"));item.categories["fee_pnl"].add(bounded(-fee*previous_fx,"Fill fees"));
                }else if(type=="fee")item.categories["fee_pnl"].add(local_base);
                else if(type=="dividend")item.categories["dividend_pnl"].add(local_base);
                else if(type=="interest")item.categories["interest_pnl"].add(local_base);
                else if(type=="split"){
                    require(std::abs(local)<=ql_paper::tolerance(before+after),"Mechanical split changed native equity beyond roundoff");item.categories["split_roundoff_pnl"].add(local_base);
                }else if(type=="external_flow"){
                    require(std::abs(local)<=ql_paper::tolerance(before+after+std::abs(flow)),"External flow introduced unexplained local P&L");item.categories["flow_roundoff_pnl"].add(local_base);
                }else item.categories["price_pnl"].add(local_base);
                stage_total.merge(item);account_total.merge(item);by_type[type].merge(item);
                Value row=item.json();row["account_id"]=id;row["stage_id"]=ids[s];row["stage_index"]=static_cast<double>(s);row["stage_event_index"]=boundary?Value():Value(static_cast<double>(index-stage_begin[s]));
                row["original_event_index"]=boundary?Value():Value(static_cast<double>(original_index++));row["type"]=type;row["boundary_mark"]=boundary;
                row["equity_before_local"]=before;row["equity_after_local"]=after;row["external_flow_local"]=flow;row["local_effect_local"]=local;row["fx_start"]=previous_fx;row["fx_end"]=f1;
                row["equity_start"]=value_before;row["equity_end"]=value_after;row["reconciliation_residual"]=residual;row["reconciliation_tolerance"]=tolerance;
                event_rows.a.push_back(row);all_events.a.push_back(row);previous_fx=f1;
            }
            const double stage_finish=history.a.at(stage_end[s]).at("equity").n;stage_total.equity_end.add(bounded(stage_finish*f1,"Stage end equity"));
            Value row=stage_total.json();row["id"]=ids[s];row["account_id"]=id;row["stage_index"]=static_cast<double>(s);row["fx_start"]=s?stage_fx[s-1]:start_fx;row["fx_end"]=f1;
            row["reconciliation"]=reconciliation(stage_total,stage_max_residual);stage_rows.a.push_back(row);all_stages.a.push_back(row);
        }
        account_total.equity_end.add(bounded(end*previous_fx,"Converted end equity"));Value row=account_total.json();row["id"]=id;row["currency"]=currency;
        row["equity_start_local"]=initial;row["equity_end_local"]=end;row["fx_start"]=start_fx;row["fx_end"]=previous_fx;row["stages"]=stage_rows;row["events"]=event_rows;
        row["reconciliation"]=reconciliation(account_total,account_max_residual);account_rows.a.push_back(row);aggregate.merge(account_total);
    }
    Value groups=Value::array();for(const auto& [type,total]:by_type){Value row=total.json();row.o.erase("equity_start");row.o.erase("equity_end");row["type"]=type;groups.a.push_back(row);}
    Value out=aggregate.json();out["reporting_currency"]=reporting;out["quote_currency"]=quote;out["accounts"]=account_rows;out["stages"]=all_stages;out["events"]=all_events;out["components_by_event_type"]=groups;
    out["reconciliation"]=reconciliation(aggregate,max_event_residual);out["accepted"]=true;out["converged"]=true;out["stage_count"]=static_cast<double>(stage_budget);out["shadow_event_count"]=static_cast<double>(event_budget);
    out["attribution_policy"]="Ordered additive money bridge at every retained native event and valuation boundary. The new stage FX quote is applied to its first event (or its boundary if empty), then held for that stage. Local P&L uses the previous cross rate; FX on opening equity and local/FX interaction are separate. External flows use the event-stage cross rate and are excluded from P&L. Categories partition the local term; fill fees are separated from execution/mark effects. Mechanical split differences and local external-flow cancellation residuals are non-economic roundoff only.";
    out["limits"]="No linked percentage return, benchmark attribution, inferred intraday FX path, executable FX price, trading instruction or GIPS-compliance claim. Missing ledger events or source lineage are host validation responsibilities.";return out;
}
} // namespace ql_fx_ledger
