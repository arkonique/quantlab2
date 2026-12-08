#pragma once

// Cash/share paper accounting. Source availability, identity and scheduling are
// bound by the host; all numerical accounting and proposal sizing are native.
namespace ql_paper {
using Numbers = std::map<std::string,double>;
inline void keys(const Value& v,std::initializer_list<const char*> allowed,const std::string& label) {
    require(v.kind==Value::Object,label+" must be an object");
    for(const auto& [key,value]:v.o){(void)value;bool found=false;for(const char* name:allowed)if(key==name){found=true;break;}require(found,label+" has unknown field: "+key);}
}
inline double scalar(const Value& v,const std::string& label) {
    require(v.kind==Value::Number&&std::isfinite(v.n),label+" must be finite numeric data");return v.n;
}
inline void symbol(const std::string& name) {
    require(!name.empty()&&name.size()<=80,"Instrument identifier must contain1 to80 characters");
    for(char c:name)require((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||c=='.'||c=='-'||c=='_'||c==':'||c=='/',"Use an explicit case-sensitive instrument identifier");
}
inline std::string currency(const Value& p) {
    const auto c=string(p,"base_currency","CAD");
    require(c=="USD"||c=="CAD"||c=="EUR"||c=="GBP"||c=="JPY"||c=="CHF"||c=="AUD"||c=="NZD","Choose a supported single base currency");return c;
}
inline Numbers numbers(const Value& v,const std::string& label,bool positive=false) {
    require(v.kind==Value::Object&&v.o.size()<=256,label+" must contain at most256 explicit symbols");Numbers out;
    for(const auto& [name,item]:v.o){symbol(name);double x=scalar(item,label);require(positive?(x>0&&x<=1e12):(x>=0&&x<=1e12),label+" value outside supported range");out[name]=x;}return out;
}
inline Value json_numbers(const Numbers& n){Value out=Value::object();for(const auto& [key,x]:n)out[key]=x;return out;}
inline double tolerance(double scale){return 1e-10*std::max(1.,std::sqrt(std::abs(scale)));}
struct Position {double quantity=0,cost=0,realized=0,income=0;};

inline Value paper_portfolio(const Value& p) {
    keys(p,{"base_currency","initial_cash","events","marks"},"paper_portfolio");
    const auto base_currency=currency(p);const double initial=number(p,"initial_cash",0);
    require(initial>=0&&initial<=1e12,"initial_cash must lie in [0,1e12]");
    const auto& events=p.at("events");require(events.kind==Value::Array&&events.a.size()<=20000,"Paper ledger supports at most20000 events per replay");
    const Numbers final_marks=numbers(p.at("marks"),"marks",true);Numbers marks;
    std::map<std::string,Position> positions;
    double cash=initial,realized=0,income=0,dividends=0,interest=0,fees=0,flows=0;
    double units=initial,unit_nav=1,peak=1,drawdown=0;
    Value history=Value::array();
    auto equity=[&](){double value=cash;for(const auto& [name,h]:positions)if(h.quantity>0){auto it=marks.find(name);require(it!=marks.end(),"Missing mark for held instrument: "+name);value+=h.quantity*it->second;}require(std::isfinite(value)&&value<=1e15,"Paper equity exceeds supported scale");return value;};
    auto record=[&](int index,const std::string& type){
        const double value=equity();
        require(cash>=0,"Paper cash cannot be negative; borrowing is unsupported");
        if(units>0)unit_nav=value/units;else require(std::abs(value)<=tolerance(value),"Positive equity without issued portfolio units");
        require(unit_nav>=0&&std::isfinite(unit_nav),"Invalid unitized portfolio value");peak=std::max(peak,unit_nav);if(peak>0)drawdown=std::max(drawdown,1-unit_nav/peak);
        Value row=Value::object();row["event_index"]=index;row["type"]=type;row["equity"]=value;row["cash"]=cash;row["units"]=units;row["unit_nav"]=unit_nav;row["drawdown"]=peak>0?1-unit_nav/peak:0;history.a.push_back(row);
    };
    record(-1,"initial");
    for(size_t i=0;i<events.a.size();++i){
        const auto& event=events.a[i];require(event.kind==Value::Object,"Paper event must be an object");const auto type=string(event,"type","");
        if(type=="mark"){
            keys(event,{"type","prices","record_history"},"mark event");(void)boolean(event,"record_history",true);marks=numbers(event.at("prices"),"mark prices",true);(void)equity();
        }else if(type=="external_flow"){
            keys(event,{"type","amount"},"external_flow event");const double amount=scalar(event.at("amount"),"amount");require(std::abs(amount)<=1e12&&amount!=0,"External flow must be nonzero within supported scale");
            const double before=equity();if(units>0)unit_nav=before/units;
            require(unit_nav>0,"Cannot issue or redeem units after zero NAV; start a separate account");
            require(cash+amount>=0,"Withdrawal exceeds available cash");
            const double next_units=units+amount/unit_nav;require(next_units>=-tolerance(units),"Withdrawal exceeds issued portfolio units");
            units=std::max(0.,next_units);cash+=amount;flows+=amount;
            if(cash==0&&equity()==0)units=0;
        }else if(type=="fill"){
            keys(event,{"type","symbol","quantity","price","fee"},"fill event");const auto name=string(event,"symbol","");symbol(name);
            const double q=scalar(event.at("quantity"),"quantity"),price=scalar(event.at("price"),"price"),fee=number(event,"fee",0);
            require(q!=0&&std::abs(q)<=1e12&&price>0&&price<=1e12&&fee>=0&&fee<=1e12&&std::abs(q*price)<=1e12,"Fill quantity, price, fee or notional outside supported range");
            auto& h=positions[name];require(positions.size()<=256,"Paper ledger supports at most256 instruments");
            const double next_cash=cash-(q*price+fee);require(next_cash>=0,"Fill exceeds available paper cash after costs");
            if(q>0){h.cost+=q*price;h.quantity+=q;require(h.quantity<=1e12,"Aggregate held quantity exceeds supported scale");}
            else {const double sold=-q;require(sold<=h.quantity,"Sell exceeds held shares; short selling is unsupported");const double removed=sold*(h.quantity>0?h.cost/h.quantity:0);const double pnl=sold*price-removed;h.realized+=pnl;realized+=pnl;h.quantity+=q;h.cost-=removed;if(h.quantity==0)h.cost=0;}
            cash=next_cash;fees+=fee;
            if(!marks.count(name))marks[name]=price;
        }else if(type=="dividend"){
            keys(event,{"type","symbol","amount"},"dividend event");const auto name=string(event,"symbol","");symbol(name);const double amount=scalar(event.at("amount"),"amount");
            require(amount>=0&&amount<=1e12&&positions.count(name)&&positions.at(name).quantity>0,"Dividend needs a held instrument and nonnegative total cash amount");cash+=amount;income+=amount;dividends+=amount;positions.at(name).income+=amount;
        }else if(type=="split"){
            keys(event,{"type","symbol","ratio"},"split event");const auto name=string(event,"symbol","");symbol(name);const double ratio=scalar(event.at("ratio"),"ratio");
            require(ratio>0&&ratio<=1e9&&positions.count(name)&&positions.at(name).quantity>0,"Split needs a held instrument and positive ratio");auto& h=positions.at(name);h.quantity*=ratio;require(h.quantity<=1e12,"Split share count exceeds supported scale");
            // Existing prices adjust mechanically; the next mark event can bind
            // an independently received ex-split market observation.
            if(marks.count(name))marks[name]/=ratio;
        }else if(type=="fee"){
            keys(event,{"type","amount"},"fee event");const double amount=scalar(event.at("amount"),"amount");require(amount>=0&&amount<=1e12&&cash-amount>=0,"Fee exceeds paper cash or is negative");cash-=amount;fees+=amount;
        }else if(type=="interest"){
            keys(event,{"type","amount"},"interest event");const double amount=scalar(event.at("amount"),"amount");require(std::abs(amount)<=1e12&&cash+amount>=0,"Interest exceeds paper cash or supported scale");cash+=amount;income+=amount;interest+=amount;
        }else throw std::invalid_argument("Unknown paper event type: "+type);
        if(type!="mark"||boolean(event,"record_history",true))record(static_cast<int>(i),type);
    }
    marks=final_marks;record(static_cast<int>(events.a.size()),"valuation");
    double unrealized=0,market_value=0;Value rows=Value::array(),attribution=Value::array();
    for(const auto& [name,h]:positions){double mv=h.quantity>0?h.quantity*marks.at(name):0,pnl=mv-h.cost;unrealized+=pnl;market_value+=mv;Value row=Value::object();row["symbol"]=name;row["quantity"]=h.quantity;row["average_cost"]=h.quantity>0?h.cost/h.quantity:0;row["cost_basis"]=h.cost;row["market_value"]=mv;row["unrealized_pnl"]=pnl;row["realized_pnl"]=h.realized;row["income"]=h.income;if(h.quantity>0)rows.a.push_back(row);attribution.a.push_back(row);}
    const double total=equity(),net=total-initial-flows,explained=realized+unrealized+income-fees,residual=net-explained;
    require(std::abs(residual)<=1e-7*std::max(1.,std::sqrt(std::abs(total)+std::abs(initial)+std::abs(flows))),"Paper accounting reconciliation failed; rescale inputs");
    Value reconciliation=Value::object();reconciliation["net_pnl"]=net;reconciliation["explained_pnl"]=explained;reconciliation["residual"]=residual;reconciliation["passed"]=true;
    Value out=Value::object();out["base_currency"]=base_currency;out["cash"]=cash;out["equity"]=total;out["market_value"]=market_value;out["positions"]=rows;out["attribution"]=attribution;out["realized_pnl"]=realized;out["unrealized_pnl"]=unrealized;out["income"]=income;out["dividend_income"]=dividends;out["interest_income"]=interest;out["fees"]=fees;out["external_flows"]=flows;out["net_external_flows"]=flows;out["net_pnl"]=net;out["total_pnl"]=net;out["reconciliation"]=reconciliation;
    out["units"]=units;out["unit_nav"]=unit_nav;out["time_weighted_return"]=unit_nav-1;out["max_drawdown"]=drawdown;out["unit_nav_history"]=history;out["event_count"]=static_cast<double>(events.a.size());out["accepted"]=true;out["converged"]=true;
    out["accounting_policy"]="Long-only cash account; weighted average trade-price cost excludes separately expensed fees. Dividends are declared total cash amounts. Splits preserve aggregate cost. Currency conversion, taxes and borrowing are absent.";
    out["return_policy"]="Unitized NAV: external flows issue/redeem units at the explicitly marked pre-flow NAV; event/final marks and costs change unit NAV. Drawdown uses this unit NAV, not cash-flow-contaminated account equity. No intermediate unobserved market extrema are inferred.";return out;
}

inline Value explicit_orders(const Value& p,const std::string& base_currency,double cash,Numbers held,const Numbers& prices,double commission,double slippage,double fixed,bool fractional,double lot) {
    const auto& requested=p.at("orders");require(requested.kind==Value::Array&&requested.a.size()<=256,"Explicit paper orders must be a list of at most256 entries");
    struct Explicit {std::string name;double q,reference,execution,fee;};std::vector<Explicit> sells,buys;Numbers seen;
    double initial=cash;for(const auto& [name,q]:held){require(prices.count(name),"Missing current mark for held instrument: "+name);initial+=q*prices.at(name);}require(initial>0&&initial<=1e12,"Paper orders require positive current equity within1e12");
    for(const auto& order:requested.a){keys(order,{"symbol","quantity"},"explicit paper order");const auto name=string(order,"symbol","");symbol(name);require(!seen.count(name),"Explicit paper orders require unique symbols");seen[name]=1;const double q=scalar(order.at("quantity"),"quantity");require(q!=0&&std::abs(q)<=1e12,"Order quantity must be nonzero within supported scale");require(prices.count(name),"Missing reference price for paper order: "+name);
        if(!fractional)require(std::abs(q/lot-std::round(q/lot))<=1e-10,"Explicit order quantity must respect account lot size");
        const double reference=prices.at(name),execution=reference*(q>0?1+slippage:1-slippage),fee=std::abs(q)*execution*commission+fixed;require(std::abs(q*reference)<=1e12,"Paper order notional exceeds1e12");held.try_emplace(name,0);require(held.size()<=256,"Paper orders support at most256 instruments");Explicit row{name,q,reference,execution,fee};(q<0?sells:buys).push_back(row);
    }
    double remaining=cash,fees=0,slippage_cost=0,turnover=0;Value orders=Value::array(),events=Value::array();
    std::sort(sells.begin(),sells.end(),[](const Explicit& a,const Explicit& b){return -a.q*a.execution-a.fee>-b.q*b.execution-b.fee;});
    auto apply=[&](const Explicit& item){require(held.at(item.name)+item.q>=0,"Paper sell exceeds held shares");const double next=remaining-(item.q*item.execution+item.fee);require(next>=0,"Explicit paper buy exceeds available cash after costs");remaining=next;held[item.name]+=item.q;require(held[item.name]<=1e12,"Aggregate held quantity exceeds supported scale");fees+=item.fee;slippage_cost+=std::abs(item.q)*item.reference*slippage;turnover+=std::abs(item.q)*item.reference;
        Value event=Value::object();event["type"]="fill";event["symbol"]=item.name;event["quantity"]=item.q;event["price"]=item.execution;event["fee"]=item.fee;events.a.push_back(event);Value row=event;row["reference_price"]=item.reference;row["side"]=item.q>0?"buy":"sell";orders.a.push_back(row);
    };for(const auto& item:sells)apply(item);for(const auto& item:buys)apply(item);
    double after=remaining;for(const auto& [name,q]:held)after+=q*prices.at(name);Numbers weights;for(const auto& [name,q]:held)weights[name]=after>0?q*prices.at(name)/after:0;double residual=initial-after-fees-slippage_cost;require(std::abs(residual)<=tolerance(initial),"Paper order value/cost reconciliation failed");
    Value out=Value::object();out["base_currency"]=base_currency;out["orders"]=orders;out["events"]=events;out["cash_after"]=remaining;out["positions_after"]=json_numbers(held);out["equity_before"]=initial;out["equity_after"]=after;out["target_equity"]=Value();out["commission"]=fees;out["slippage_cost"]=slippage_cost;out["total_cost"]=fees+slippage_cost;out["turnover"]=turnover;out["turnover_fraction"]=turnover/initial;out["realized_weights"]=json_numbers(weights);out["target_weights"]=Value();out["cash_weight"]=after>0?remaining/after:0;out["max_weight_error"]=Value();out["reconciliation_residual"]=residual;out["allow_fractional"]=fractional;out["accepted"]=true;out["converged"]=true;out["execution_policy"]="Explicit simulated quantities at declared reference prices plus proportional slippage, commission and fixed fees. Sells precede buys. No partial filling, borrowing, routing or executable liquidity claim.";return out;
}

inline Value paper_rebalance(const Value& p) {
    keys(p,{"base_currency","cash","positions","prices","target_weights","orders","commission_bps","slippage_bps","fixed_fee","allow_fractional","lot_size"},"paper_rebalance");const auto base_currency=currency(p);
    const double cash=number(p,"cash",0),commission=number(p,"commission_bps",0)/10000,slippage=number(p,"slippage_bps",0)/10000,fixed=number(p,"fixed_fee",0),lot=number(p,"lot_size",1);const bool fractional=boolean(p,"allow_fractional",true);
    require(cash>=0&&cash<=1e12&&commission>=0&&commission<=.1&&slippage>=0&&slippage<=.1&&fixed>=0&&fixed<=1e9&&lot>0&&lot<=1e12,"Rebalance cash, costs or lot size outside supported range");
    require(p.has("orders")!=p.has("target_weights"),"Provide explicit orders or target_weights exclusively");
    Numbers held=numbers(p.at("positions"),"positions"),prices=numbers(p.at("prices"),"prices",true);
    if(p.has("orders"))return explicit_orders(p,base_currency,cash,held,prices,commission,slippage,fixed,fractional,lot);
    Numbers weights=numbers(p.at("target_weights"),"target_weights");
    double sum=0,equity_before=cash;for(const auto& [name,w]:weights){require(w<=1,"Target weights must lie in [0,1]");sum+=w;held.try_emplace(name,0);}require(sum<=1+1e-12,"Target weights must sum to at most one");require(held.size()<=256,"Rebalance supports at most256 instruments");
    for(const auto& [name,q]:held){require(prices.count(name),"Missing rebalance price for "+name);equity_before+=q*prices.at(name);}require(equity_before>0&&equity_before<=1e12,"Rebalance requires positive equity within1e12");
    struct Asset{std::string name;double q,price,w;};std::vector<Asset> assets;Vec cuts={0,equity_before};
    for(const auto& [name,q]:held){const double price=prices.at(name),w=weights.count(name)?weights.at(name):0;assets.push_back({name,q,price,w});if(w>0){double e=q*price/w;if(e>0&&e<equity_before)cuts.push_back(e);}}
    std::sort(cuts.begin(),cuts.end());cuts.erase(std::unique(cuts.begin(),cuts.end()),cuts.end());
    auto trading_cost=[&](double equity){double cost=0;for(const auto& a:assets){double delta=a.w*equity-a.q*a.price;if(std::abs(delta)<=1e-12*std::max(1.,equity_before))continue;double side=delta>0?1.:-1.;cost+=std::abs(delta)*(slippage+commission*(1+side*slippage))+fixed;}return cost;};
    const double tol=tolerance(equity_before);double target_equity=-1;
    auto consider=[&](double value){if(value<0||value>equity_before)return;double error=value+trading_cost(value)-equity_before;if(std::abs(error)<=tol)target_equity=std::max(target_equity,value);};
    for(double point:cuts)consider(point);
    for(size_t i=1;i<cuts.size();++i){double mid=.5*(cuts[i-1]+cuts[i]),a_cost=0,b_cost=0;for(const auto& a:assets){const double delta=a.w*mid-a.q*a.price;if(delta==0)continue;const double side=delta>0?1.:-1.,rate=slippage+commission*(1+side*slippage);a_cost+=side*rate*a.w;b_cost-=side*rate*a.q*a.price;b_cost+=fixed;}require(1+a_cost>0,"Unstable post-cost rebalance equation");double candidate=(equity_before-b_cost)/(1+a_cost);if(candidate>=cuts[i-1]-tol&&candidate<=cuts[i]+tol)consider(std::min(equity_before,std::max(0.,candidate)));}
    require(target_equity>=0,"No cash-feasible post-cost target exists for these fixed fees and weights");
    struct Order{Asset asset;double delta,execution,fee;};std::vector<Order> sells,buys;
    for(const auto& a:assets){double desired=a.w*target_equity/a.price;if(!fractional)desired=std::floor(desired/lot+1e-12)*lot;double delta=desired-a.q;if(std::abs(delta)*a.price<=1e-12*std::max(1.,equity_before))continue;double execution=a.price*(delta>0?1+slippage:1-slippage),fee=std::abs(delta)*execution*commission+fixed;Order order{a,delta,execution,fee};(delta<0?sells:buys).push_back(order);}
    double remaining=cash,commission_paid=0,slippage_cost=0,turnover=0;Numbers final=held;Value orders=Value::array(),events=Value::array();
    auto execute=[&](Order order){double q=order.delta;
        if(q>0&&q*order.execution+order.fee>remaining){
            double affordable=remaining>fixed?(remaining-fixed)/(order.execution*(1+commission)):0;q=std::min(q,fractional?affordable:std::floor(affordable/lot)*lot);
            for(int i=0;i<32&&q>0;++i){order.fee=q*order.execution*commission+fixed;if(q*order.execution+order.fee<=remaining)break;q=fractional?std::nextafter(q,0.):std::max(0.,q-lot);}
            if(q<=0)return;order.fee=q*order.execution*commission+fixed;
        }
        remaining-=q*order.execution+order.fee;require(remaining>=0,"Rebalance would overdraw cash");final[order.asset.name]+=q;require(final[order.asset.name]>=0&&final[order.asset.name]<=1e12,"Rebalance holding quantity outside supported range");commission_paid+=order.fee;slippage_cost+=std::abs(q)*order.asset.price*slippage;turnover+=std::abs(q)*order.asset.price;Value row=Value::object();row["type"]="fill";row["symbol"]=order.asset.name;row["quantity"]=q;row["price"]=order.execution;row["fee"]=order.fee;events.a.push_back(row);row["reference_price"]=order.asset.price;row["side"]=q>0?"buy":"sell";orders.a.push_back(row);
    };
    std::sort(sells.begin(),sells.end(),[](const Order& a,const Order& b){return -a.delta*a.execution-a.fee>-b.delta*b.execution-b.fee;});
    for(const auto& order:sells)execute(order);for(const auto& order:buys)execute(order);
    double final_equity=remaining;for(const auto& [name,q]:final)final_equity+=q*prices.at(name);Numbers realized_weights;double max_error=0;for(const auto& [name,q]:final){double weight=final_equity>0?q*prices.at(name)/final_equity:0;realized_weights[name]=weight;max_error=std::max(max_error,std::abs(weight-(weights.count(name)?weights.at(name):0)));}
    const double residual=equity_before-final_equity-commission_paid-slippage_cost;require(std::abs(residual)<=std::max(tol,1e-10),"Rebalance value/cost reconciliation failed");
    Value out=Value::object();out["base_currency"]=base_currency;out["orders"]=orders;out["events"]=events;out["cash_after"]=remaining;out["positions_after"]=json_numbers(final);out["equity_before"]=equity_before;out["equity_after"]=final_equity;out["target_equity"]=target_equity;out["commission"]=commission_paid;out["slippage_cost"]=slippage_cost;out["total_cost"]=commission_paid+slippage_cost;out["turnover"]=turnover;out["turnover_fraction"]=turnover/equity_before;out["realized_weights"]=json_numbers(realized_weights);out["target_weights"]=json_numbers(weights);out["cash_weight"]=final_equity>0?remaining/final_equity:0;out["max_weight_error"]=max_error;out["reconciliation_residual"]=residual;out["allow_fractional"]=fractional;out["accepted"]=true;out["converged"]=true;
    out["execution_policy"]="Simulated fills only. Explicit current marks and proportional slippage/commission plus fixed per-order fees. Native piecewise post-cost-equity solve; sells precede buys. Nonfractional targets round down to lots and later buys are reduced if required for available cash; remaining tracking error and cash are reported.";return out;
}
}
