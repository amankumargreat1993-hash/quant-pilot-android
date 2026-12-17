//+------------------------------------------------------------------+
//| ICMarkets_QuantPilot_Bridge.mq5                                  |
//| QUANT PILOT - operator-approved IC Markets MT5 DEMO bridge       |
//|                                                                  |
//| Safety: the backend only releases DEMO-approved signals.         |
//| REAL account execution is blocked both here and server-side.     |
//+------------------------------------------------------------------+
#property copyright "QUANT PILOT"
#property version   "1.00"
#property strict
#property description "Polls QUANT PILOT for manually approved DEMO signals; market orders include SL and TP in the same request."

#include <Trade/Trade.mqh>

input string InpBackendBaseUrl = "http://127.0.0.1:8000"; // Use a trusted reachable backend address
input string InpBridgeToken = "SET_QP_MT5_BRIDGE_TOKEN"; // Must match backend/.env
input int    InpPollSeconds = 3;
input double InpRiskPercent = 0.25;       // Percent of MT5 DEMO equity per trade
input double InpMaxDailyLossPercent = 2.0; // Pause new trades after daily equity loss reaches this %
input double InpMaxEntryDeviationPct = 0.50;
input double InpMaxSpreadPoints = 80.0;   // Set per IC Markets symbol/digits
input int    InpMaxPositionsForMagic = 1;
input long   InpMagicNumber = 17122026;
input int    InpDeviationPoints = 20;
input bool   InpEnableRealTrading = false; // Backend REAL lock also rejects real-account requests

CTrade trade;
bool g_busy = false;
string g_last_status = "Starting";

string AccountModeText()
{
   ENUM_ACCOUNT_TRADE_MODE mode = (ENUM_ACCOUNT_TRADE_MODE)AccountInfoInteger(ACCOUNT_TRADE_MODE);
   if(mode == ACCOUNT_TRADE_MODE_DEMO) return "DEMO";
   if(mode == ACCOUNT_TRADE_MODE_REAL) return "REAL";
   if(mode == ACCOUNT_TRADE_MODE_CONTEST) return "CONTEST";
   return "UNKNOWN";
}

bool IsICMarketsServer()
{
   string server = AccountInfoString(ACCOUNT_SERVER);
   StringToLower(server);
   return StringFind(server, "icmarkets") >= 0;
}

string Trim(string value)
{
   StringTrimLeft(value);
   StringTrimRight(value);
   return value;
}

string BackendBaseUrl()
{
   string value = Trim(InpBackendBaseUrl);
   while(StringLen(value) > 0 && StringGetCharacter(value, StringLen(value) - 1) == '/')
      value = StringSubstr(value, 0, StringLen(value) - 1);
   return value;
}

string UrlEncode(const string value)
{
   uchar bytes[];
   int copied = StringToCharArray(value, bytes, 0, WHOLE_ARRAY, CP_UTF8);
   int length = copied > 0 ? copied - 1 : 0;
   string encoded = "";
   for(int i = 0; i < length; ++i)
   {
      int byte_value = (int)bytes[i];
      bool safe = (byte_value >= 48 && byte_value <= 57) ||
                  (byte_value >= 65 && byte_value <= 90) ||
                  (byte_value >= 97 && byte_value <= 122) ||
                  byte_value == 45 || byte_value == 46 || byte_value == 95 || byte_value == 126;
      if(safe)
         encoded += CharToString((uchar)byte_value);
      else
         encoded += StringFormat("%%%02X", byte_value);
   }
   return encoded;
}

void StringToWebRequestBytes(const string value, char &bytes[])
{
   // StringToCharArray / CharArrayToString use uchar[], while WebRequest
   // requires char[]. Convert byte-for-byte so this compiles against MQL5's
   // documented signatures and preserves UTF-8 payload bytes.
   uchar utf8[];
   int copied = StringToCharArray(value, utf8, 0, WHOLE_ARRAY, CP_UTF8);
   int length = copied > 0 ? copied - 1 : 0; // omit trailing NUL
   ArrayResize(bytes, length);
   for(int i = 0; i < length; ++i)
      bytes[i] = (char)utf8[i];
}

string WebRequestBytesToString(const char &bytes[])
{
   int length = ArraySize(bytes);
   uchar utf8[];
   ArrayResize(utf8, length);
   for(int i = 0; i < length; ++i)
      utf8[i] = (uchar)bytes[i];
   return CharArrayToString(utf8, 0, -1, CP_UTF8);
}

bool HttpRequest(const string method, const string url, const string body, string &response, int &http_code)
{
   char data[];
   StringToWebRequestBytes(body, data);
   char result[];
   string result_headers;
   string headers = "X-QP-MT5-Token: " + InpBridgeToken + "\r\n";
   if(method == "POST") headers = "Content-Type: application/json\r\n" + headers;
   ResetLastError();
   http_code = WebRequest(method, url, headers, 6000, data, result, result_headers);
   if(http_code == -1)
   {
      g_last_status = "WebRequest failed: " + IntegerToString(GetLastError());
      response = "";
      return false;
   }
   response = WebRequestBytesToString(result);
   return true;
}

double DailyStartEquity()
{
   MqlDateTime parts;
   TimeToStruct(TimeTradeServer(), parts);
   string key = "QP_DAY_" + (string)AccountInfoInteger(ACCOUNT_LOGIN) + "_" +
      (string)InpMagicNumber + "_" + IntegerToString(parts.year) +
      IntegerToString(parts.mon) + IntegerToString(parts.day);
   if(!GlobalVariableCheck(key))
      GlobalVariableSet(key, AccountInfoDouble(ACCOUNT_EQUITY));
   return GlobalVariableGet(key);
}

bool DailyLossLimitReached()
{
   if(InpMaxDailyLossPercent <= 0.0) return false;
   double start_equity = DailyStartEquity();
   if(start_equity <= 0.0) return true;
   double current_equity = AccountInfoDouble(ACCOUNT_EQUITY);
   double loss_percent = (start_equity - current_equity) / start_equity * 100.0;
   return loss_percent >= InpMaxDailyLossPercent;
}

bool IsDuplicatePosition()
{
   int count = 0;
   for(int i = PositionsTotal() - 1; i >= 0; --i)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) == _Symbol &&
         PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         count++;
   }
   return count >= InpMaxPositionsForMagic;
}

int VolumeDigits(const double step)
{
   for(int digits = 0; digits <= 8; ++digits)
      if(MathAbs(NormalizeDouble(step, digits) - step) < 0.000000001)
         return digits;
   return 8;
}

double RiskVolume(const ENUM_ORDER_TYPE order_type, const double market_price, const double stop_price)
{
   double one_lot_result = 0.0;
   if(!OrderCalcProfit(order_type, _Symbol, 1.0, market_price, stop_price, one_lot_result))
   {
      g_last_status = "OrderCalcProfit failed; trade skipped";
      return 0.0;
   }
   double loss_per_lot = MathAbs(one_lot_result);
   if(loss_per_lot <= 0.0) return 0.0;
   double risk_budget = AccountInfoDouble(ACCOUNT_EQUITY) * InpRiskPercent / 100.0;
   if(risk_budget <= 0.0) return 0.0;

   double minimum = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maximum = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   if(minimum <= 0.0 || maximum <= 0.0 || step <= 0.0) return 0.0;

   double raw = MathMin(maximum, risk_budget / loss_per_lot);
   double volume = MathFloor((raw + 1e-10) / step) * step;
   volume = NormalizeDouble(volume, VolumeDigits(step));
   if(volume + 1e-10 < minimum)
   {
      g_last_status = "Minimum lot would exceed the risk budget; signal skipped";
      return 0.0;
   }
   double actual_loss = loss_per_lot * volume;
   if(actual_loss > risk_budget + 0.01)
   {
      g_last_status = "Quantized volume exceeds risk budget; signal skipped";
      return 0.0;
   }
   return volume;
}

bool VerifyProtectiveStops(ulong &position_ticket)
{
   position_ticket = 0;
   for(int attempt = 0; attempt < 5; ++attempt)
   {
      for(int i = PositionsTotal() - 1; i >= 0; --i)
      {
         ulong ticket = PositionGetTicket(i);
         if(ticket == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) != _Symbol ||
            PositionGetInteger(POSITION_MAGIC) != InpMagicNumber)
            continue;
         double sl = PositionGetDouble(POSITION_SL);
         double tp = PositionGetDouble(POSITION_TP);
         if(sl > 0.0 && tp > 0.0)
         {
            position_ticket = ticket;
            return true;
         }
         // Do not leave an unprotected position after an accepted order.
         trade.PositionClose(ticket);
         g_last_status = "Protective SL/TP missing; position close requested";
         return false;
      }
      Sleep(150);
   }
   return false;
}

void ReportResult(const string signal_id, const string status, const ulong ticket,
                  const double volume, const double fill_price, const uint retcode,
                  const string message)
{
   string safe_message = message;
   StringReplace(safe_message, "\\", "\\\\");
   StringReplace(safe_message, "\"", "'");
   StringReplace(safe_message, "\r", " ");
   StringReplace(safe_message, "\n", " ");
   string body = "{\"signal_id\":\"" + signal_id + "\",\"status\":\"" + status +
      "\",\"ticket\":" + (string)ticket + ",\"volume\":" + DoubleToString(volume, 8) +
      ",\"fill_price\":" + DoubleToString(fill_price, _Digits) +
      ",\"retcode\":" + (string)retcode + ",\"message\":\"" + safe_message +
      "\",\"terminal_login\":\"" + (string)AccountInfoInteger(ACCOUNT_LOGIN) +
      "\",\"terminal_server\":\"" + AccountInfoString(ACCOUNT_SERVER) + "\"}";
   string reply;
   int code = 0;
   string url = BackendBaseUrl() + "/api/mt5/bridge/result";
   if(!HttpRequest("POST", url, body, reply, code) || code < 200 || code >= 300)
      Print("QUANT PILOT: result report failed HTTP=", code, " reply=", reply);
}

void ProcessSignal(const string &fields[])
{
   if(ArraySize(fields) != 7) return;
   string signal_id = fields[0];
   string global_key = "QP_DONE_" + StringSubstr(signal_id, 0, 40);
   if(GlobalVariableCheck(global_key))
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "This signal ID was already processed by this terminal; duplicate blocked.");
      return;
   }
   string symbol = fields[1];
   string direction = fields[2];
   double entry = StringToDouble(fields[3]);
   double stop = StringToDouble(fields[4]);
   double target = StringToDouble(fields[5]);
   string mode = fields[6];

   if(mode != "DEMO" || AccountModeText() != "DEMO")
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "This release accepts DEMO signals on an IC Markets DEMO terminal only.");
      return;
   }
   if(InpEnableRealTrading)
      Print("QUANT PILOT: InpEnableRealTrading is ignored; backend REAL execution is locked.");
   if(symbol != _Symbol)
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Signal symbol must exactly match this chart symbol; no suffix guessing is allowed.");
      return;
   }
   if(DailyLossLimitReached())
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Daily equity loss limit reached; new entries paused.");
      return;
   }
   if(IsDuplicatePosition())
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Position limit for this magic number/symbol reached.");
      return;
   }
   if(entry <= 0.0 || stop <= 0.0 || target <= 0.0 ||
      (direction == "BUY" && !(stop < entry && entry < target)) ||
      (direction == "SELL" && !(target < entry && entry < stop)) ||
      (direction != "BUY" && direction != "SELL"))
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Invalid entry/SL/TP geometry.");
      return;
   }

   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick) || tick.ask <= 0.0 || tick.bid <= 0.0)
   {
      ReportResult(signal_id, "FAILED", 0, 0.0, 0.0, 0, "No fresh MT5 tick available.");
      return;
   }
   double spread_points = (tick.ask - tick.bid) / _Point;
   if(InpMaxSpreadPoints > 0.0 && spread_points > InpMaxSpreadPoints)
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Spread exceeds configured maximum.");
      return;
   }
   ENUM_ORDER_TYPE order_type = (direction == "BUY" ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   double market_price = (direction == "BUY" ? tick.ask : tick.bid);
   if(MathAbs(market_price - entry) / entry * 100.0 > InpMaxEntryDeviationPct)
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Current broker quote deviates too far from presenter entry.");
      return;
   }
   double volume = RiskVolume(order_type, market_price, stop);
   if(volume <= 0.0)
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, g_last_status);
      return;
   }

   // Mark before the order call: a terminal restart cannot re-submit a claimed
   // signal after the server claim lease expires.
   GlobalVariableSet(global_key, (double)TimeCurrent());
   trade.SetExpertMagicNumber((ulong)InpMagicNumber);
   trade.SetDeviationInPoints(InpDeviationPoints);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetAsyncMode(false);
   bool sent = false;
   if(direction == "BUY") sent = trade.Buy(volume, _Symbol, 0.0, stop, target, "QP " + signal_id);
   else sent = trade.Sell(volume, _Symbol, 0.0, stop, target, "QP " + signal_id);

   uint retcode = trade.ResultRetcode();
   if(sent && retcode == TRADE_RETCODE_PLACED)
   {
      // An accepted/pending request is not proof of a fill. Record it without
      // claiming execution; this signal ID stays consumed on this terminal.
      ReportResult(signal_id, "PLACED", trade.ResultOrder(), volume, 0.0, retcode,
                   "Broker accepted the request but the market fill is not yet confirmed; verify order and protective exits in MT5.");
      g_last_status = "Order placed · fill not confirmed · " + signal_id;
      return;
   }
   bool accepted = sent && (retcode == TRADE_RETCODE_DONE || retcode == TRADE_RETCODE_DONE_PARTIAL);
   if(!accepted)
   {
      ReportResult(signal_id, "FAILED", 0, volume, 0.0, retcode, trade.ResultRetcodeDescription());
      return;
   }

   ulong position_ticket = 0;
   if(!VerifyProtectiveStops(position_ticket))
   {
      ReportResult(signal_id, "FAILED", 0, volume, trade.ResultPrice(), retcode,
                   "Order accepted but a verified position with both protective SL and TP was not found; close requested if position existed.");
      return;
   }
   double fill_price = PositionGetDouble(POSITION_PRICE_OPEN);
   ReportResult(signal_id, "EXECUTED", position_ticket, PositionGetDouble(POSITION_VOLUME), fill_price,
                retcode, "IC Markets DEMO position opened and protective SL/TP verified.");
   g_last_status = "DEMO trade opened · " + signal_id;
   Print("QUANT PILOT: ", g_last_status, " | ", symbol, " ", direction, " volume=", volume,
         " entry=", DoubleToString(fill_price, _Digits), " SL=", stop, " TP=", target);
}

void PollBackend()
{
   if(g_busy) return;
   g_busy = true;
   if(!IsICMarketsServer())
   {
      g_last_status = "Not an IC Markets server; EA bridge disabled";
      g_busy = false;
      return;
   }
   if(AccountModeText() != "DEMO")
   {
      g_last_status = "Only an IC Markets DEMO account is accepted";
      g_busy = false;
      return;
   }
   if(InpBridgeToken == "" || InpBridgeToken == "SET_QP_MT5_BRIDGE_TOKEN")
   {
      g_last_status = "Set the bridge token in EA inputs";
      g_busy = false;
      return;
   }
   string url = BackendBaseUrl() + "/api/mt5/bridge/next.txt?symbol=" + UrlEncode(_Symbol) +
      "&account_mode=" + UrlEncode(AccountModeText()) +
      "&terminal_login=" + UrlEncode((string)AccountInfoInteger(ACCOUNT_LOGIN)) +
      "&terminal_server=" + UrlEncode(AccountInfoString(ACCOUNT_SERVER));
   string response;
   int code = 0;
   if(!HttpRequest("GET", url, "", response, code)) { g_busy = false; return; }
   response = Trim(response);
   if(code == 423 || StringFind(response, "LOCKED|") == 0)
   {
      g_last_status = "REAL account blocked by server safety lock";
      g_busy = false;
      return;
   }
   if(code != 200)
   {
      g_last_status = "Bridge HTTP error " + IntegerToString(code);
      g_busy = false;
      return;
   }
   if(response == "EMPTY" || response == "")
   {
      g_last_status = "Connected · waiting for approved DEMO signal";
      g_busy = false;
      return;
   }
   string fields[];
   ushort separator = StringGetCharacter("|", 0);
   int count = StringSplit(response, separator, fields);
   if(count == 7) ProcessSignal(fields);
   else g_last_status = "Invalid signal payload received";
   g_busy = false;
}

int OnInit()
{
   string backend = BackendBaseUrl();
   if((StringFind(backend, "http://") != 0 && StringFind(backend, "https://") != 0) ||
      InpPollSeconds < 1 || InpPollSeconds > 30 || InpRiskPercent <= 0.0 || InpRiskPercent > 1.0 ||
      InpMaxDailyLossPercent < 0.0 || InpMaxDailyLossPercent > 10.0 ||
      InpMaxEntryDeviationPct < 0.0 || InpMaxEntryDeviationPct > 5.0 ||
      InpMaxSpreadPoints < 0.0 || InpMaxPositionsForMagic < 1 || InpMaxPositionsForMagic > 10)
      return INIT_PARAMETERS_INCORRECT;
   trade.SetExpertMagicNumber((ulong)InpMagicNumber);
   EventSetTimer(InpPollSeconds);
   Comment("QUANT PILOT IC Markets MT5 bridge\nMode: DEMO only\n", g_last_status);
   Print("QUANT PILOT bridge loaded. Attach to the exact IC Markets symbol chart. REAL trading is locked.");
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   Comment("");
}

void OnTimer()
{
   PollBackend();
   Comment("QUANT PILOT IC Markets MT5 bridge\nAccount: ", AccountModeText(),
           "\nSymbol: ", _Symbol, "\n", g_last_status,
           "\nDaily loss limit: ", DoubleToString(InpMaxDailyLossPercent, 2), "%",
           "\nReal execution: HARD LOCKED");
}

void OnTick()
{
   // The timer performs bounded HTTP polling. No per-tick server traffic.
}
