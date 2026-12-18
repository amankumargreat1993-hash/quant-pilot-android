//+------------------------------------------------------------------+
//| ICMarkets_QuantPilot_Bridge.mq5                                  |
//| QUANT PILOT - automatic IC Markets MT5 trade lifecycle bridge   |
//|                                                                  |
//| Validated presenter instructions are queued automatically.      |
//| Account mode must match the requested DEMO/LIVE execution mode. |
//+------------------------------------------------------------------+
#property copyright "QUANT PILOT"
#property version   "1.00"
#property strict
#property description "Automatic IC Markets MT5 entries, presenter lifecycle actions, protective SL/TP and R-based trailing."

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
input bool   InpAllowRealAccounts = true;   // Dashboard LIVE mode must also match a terminal REAL account
input double InpTrailStartR = 1.0;          // Move SL to breakeven after 1R
input double InpTrailAdvanceR = 0.5;         // Trail in 0.5R increments after 2R
input double InpPartialExitAtR = 1.5;        // Partial exit once at 1.5R
input double InpPartialExitFraction = 0.5;   // Close half if a valid residual volume remains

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
         bool closed = trade.PositionClose(ticket);
         uint close_code = trade.ResultRetcode();
         if(!closed || (close_code != TRADE_RETCODE_DONE && close_code != TRADE_RETCODE_DONE_PARTIAL))
            g_last_status = "CRITICAL: protective SL/TP missing and emergency close not confirmed";
         else
            g_last_status = "Protective SL/TP missing; emergency close confirmed";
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
      "\",\"terminal_server\":\"" + AccountInfoString(ACCOUNT_SERVER) +
      "\",\"account_mode\":\"" + AccountModeText() + "\"}";
   string reply;
   int code = 0;
   string url = BackendBaseUrl() + "/api/mt5/bridge/result";
   if(!HttpRequest("POST", url, body, reply, code) || code < 200 || code >= 300)
      Print("QUANT PILOT: result report failed HTTP=", code, " reply=", reply);
}

bool ModeMatches(const string requested_mode)
{
   string actual = AccountModeText();
   if(actual == "DEMO") return requested_mode == "DEMO";
   if(actual == "REAL") return requested_mode == "LIVE" && InpAllowRealAccounts;
   return false;
}

string PositionGlobalKey(const string prefix, const ulong ticket)
{
   return prefix + (string)AccountInfoInteger(ACCOUNT_LOGIN) + "_" + (string)ticket;
}

bool ClosePartialPosition(const ulong ticket, const double requested_volume)
{
   if(!PositionSelectByTicket(ticket)) return false;
   string symbol = PositionGetString(POSITION_SYMBOL);
   ENUM_POSITION_TYPE position_type = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
   double current_volume = PositionGetDouble(POSITION_VOLUME);
   double step = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
   double minimum = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
   if(step <= 0.0 || minimum <= 0.0) return false;
   double volume = MathFloor((requested_volume + 1e-10) / step) * step;
   volume = NormalizeDouble(volume, VolumeDigits(step));
   if(volume < minimum || volume >= current_volume || current_volume - volume < minimum) return false;
   trade.SetExpertMagicNumber((ulong)InpMagicNumber);
   trade.SetDeviationInPoints(InpDeviationPoints);
   trade.SetTypeFillingBySymbol(symbol);
   trade.SetAsyncMode(false);
   bool sent = false;
   if((ENUM_ACCOUNT_MARGIN_MODE)AccountInfoInteger(ACCOUNT_MARGIN_MODE) == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
   {
      sent = trade.PositionClosePartial(ticket, volume, (ulong)InpDeviationPoints);
      uint code = trade.ResultRetcode();
      return sent && (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_DONE_PARTIAL);
   }
   // Netting accounts reduce the existing position with an opposite DEAL tied to its ticket.
   MqlTick tick;
   if(!SymbolInfoTick(symbol, tick)) return false;
   MqlTradeRequest request = {};
   MqlTradeResult result = {};
   request.action = TRADE_ACTION_DEAL;
   request.position = ticket;
   request.symbol = symbol;
   request.volume = volume;
   request.type = (position_type == POSITION_TYPE_BUY ? ORDER_TYPE_SELL : ORDER_TYPE_BUY);
   request.price = (request.type == ORDER_TYPE_SELL ? tick.bid : tick.ask);
   request.deviation = (ulong)InpDeviationPoints;
   request.magic = (ulong)InpMagicNumber;
   request.comment = "QP partial exit";
   long fill_flags = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
   request.type_filling = ((fill_flags & SYMBOL_FILLING_IOC) != 0 ? ORDER_FILLING_IOC : ORDER_FILLING_FOK);
   if(!OrderSend(request, result)) return false;
   return result.retcode == TRADE_RETCODE_DONE || result.retcode == TRADE_RETCODE_DONE_PARTIAL;
}

void ReportActionResult(const string action_id, const string status, const ulong ticket,
                        const double volume, const double closed_volume, const double stop_loss, const double target,
                        const uint retcode, const string message)
{
   string safe_message = message;
   StringReplace(safe_message, "\\", "\\\\");
   StringReplace(safe_message, "\"", "'");
   StringReplace(safe_message, "\r", " ");
   StringReplace(safe_message, "\n", " ");
   string body = "{\"action_id\":\"" + action_id + "\",\"status\":\"" + status +
      "\",\"ticket\":" + (string)ticket + ",\"volume\":" + DoubleToString(volume, 8) +
      ",\"closed_volume\":" + DoubleToString(closed_volume, 8) + ",\"stop_loss\":" + DoubleToString(stop_loss, _Digits) + ",\"target\":" + DoubleToString(target, _Digits) +
      ",\"retcode\":" + (string)retcode + ",\"message\":\"" + safe_message +
      "\",\"terminal_login\":\"" + (string)AccountInfoInteger(ACCOUNT_LOGIN) +
      "\",\"terminal_server\":\"" + AccountInfoString(ACCOUNT_SERVER) +
      "\",\"account_mode\":\"" + AccountModeText() + "\"}";
   string reply; int code = 0;
   if(!HttpRequest("POST", BackendBaseUrl() + "/api/mt5/bridge/action-result", body, reply, code) || code < 200 || code >= 300)
      Print("QUANT PILOT: action result report failed HTTP=", code, " reply=", reply);
}

void ProcessAction(const string &fields[])
{
   if(ArraySize(fields) != 8) return;
   string action_id = fields[1];
   string action = fields[2];
   string symbol = fields[3];
   double value = StringToDouble(fields[4]);
   double quantity = StringToDouble(fields[5]);
   ulong ticket = (ulong)StringToInteger(fields[6]);
   string mode = fields[7];
   string action_done_key = "QP_ACTION_DONE_" + StringSubstr(action_id, 0, 40);
   string action_qty_key = "QP_ACTION_QTY_" + StringSubstr(action_id, 0, 40);
   if(GlobalVariableCheck(action_done_key))
   {
      double completed_closed = GlobalVariableCheck(action_qty_key) ? GlobalVariableGet(action_qty_key) : 0.0;
      double left_volume = PositionSelectByTicket(ticket) ? PositionGetDouble(POSITION_VOLUME) : 0.0;
      ReportActionResult(action_id, "EXECUTED", ticket, left_volume, completed_closed,
         PositionSelectByTicket(ticket) ? PositionGetDouble(POSITION_SL) : 0.0,
         PositionSelectByTicket(ticket) ? PositionGetDouble(POSITION_TP) : 0.0,
         TRADE_RETCODE_DONE, "Previously confirmed action replayed idempotently.");
      return;
   }
   if(!ModeMatches(mode) || AccountModeText() == "CONTEST")
   {
      ReportActionResult(action_id, "SKIPPED", ticket, 0, 0, 0, 0, 0, "Requested mode does not match the connected IC Markets account mode.");
      return;
   }
   if(symbol != _Symbol || !PositionSelectByTicket(ticket) ||
      PositionGetString(POSITION_SYMBOL) != symbol || PositionGetInteger(POSITION_MAGIC) != InpMagicNumber)
   {
      ReportActionResult(action_id, "SKIPPED", ticket, 0, 0, 0, 0, 0, "Exact symbol/ticket/magic position was not found on this chart.");
      return;
   }
   ENUM_POSITION_TYPE type = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
   double old_sl = PositionGetDouble(POSITION_SL);
   double old_tp = PositionGetDouble(POSITION_TP);
   double current_volume = PositionGetDouble(POSITION_VOLUME);
   trade.SetExpertMagicNumber((ulong)InpMagicNumber);
   trade.SetDeviationInPoints(InpDeviationPoints);
   trade.SetTypeFillingBySymbol(symbol);
   trade.SetAsyncMode(false);
   bool sent = false;
   if(action == "MODIFY_SL")
   {
      MqlTick tick;
      if(!SymbolInfoTick(symbol, tick) || value <= 0.0 ||
         (type == POSITION_TYPE_BUY && !(value > old_sl && value < tick.bid)) ||
         (type == POSITION_TYPE_SELL && !(old_sl == 0.0 || (value < old_sl && value > tick.ask))))
      {
         ReportActionResult(action_id, "SKIPPED", ticket, current_volume, 0, old_sl, old_tp, 0, "New stop is not a valid tighter stop on the correct side of market.");
         return;
      }
      sent = trade.PositionModify(ticket, value, old_tp);
   }
   else if(action == "MODIFY_TARGET")
   {
      MqlTick tick;
      if(!SymbolInfoTick(symbol, tick) || value <= 0.0 ||
         (type == POSITION_TYPE_BUY && value <= tick.ask) || (type == POSITION_TYPE_SELL && value >= tick.bid))
      {
         ReportActionResult(action_id, "SKIPPED", ticket, current_volume, 0, old_sl, old_tp, 0, "New target is on the wrong side of the current market.");
         return;
      }
      sent = trade.PositionModify(ticket, old_sl, value);
   }
   else if(action == "PARTIAL_EXIT")
   {
      double requested_partial = quantity;
      // A presenter may say "book partial" without an exact volume. Use the
      // broker's volume step/minimum checks in ClosePartialPosition.
      if(requested_partial <= 0.0) requested_partial = current_volume * InpPartialExitFraction;
      sent = ClosePartialPosition(ticket, requested_partial);
   }
   else if(action == "FULL_EXIT")
      sent = trade.PositionClose(ticket, (ulong)InpDeviationPoints);
   else
   {
      ReportActionResult(action_id, "SKIPPED", ticket, current_volume, 0, old_sl, old_tp, 0, "Unsupported MT5 lifecycle command.");
      return;
   }
   uint code = trade.ResultRetcode();
   bool accepted = sent && (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_DONE_PARTIAL);
   if(!accepted)
   {
      ReportActionResult(action_id, "FAILED", ticket, current_volume, 0, old_sl, old_tp, code, trade.ResultRetcodeDescription());
      return;
   }
   double new_sl = old_sl, new_tp = old_tp, remaining = 0.0;
   bool still_open = PositionSelectByTicket(ticket);
   if(still_open)
   {
      new_sl = PositionGetDouble(POSITION_SL);
      new_tp = PositionGetDouble(POSITION_TP);
      remaining = PositionGetDouble(POSITION_VOLUME);
   }
   if(action == "FULL_EXIT" && still_open && remaining > 0.0)
   {
      ReportActionResult(action_id, "FAILED", ticket, remaining, 0, new_sl, new_tp, code, "Close request was accepted but position remains open; automatic reconciliation will retry only after checking the ticket.");
      return;
   }
   if(action == "MODIFY_SL" && MathAbs(new_sl - value) > _Point * 2)
   {
      ReportActionResult(action_id, "FAILED", ticket, remaining, 0, new_sl, new_tp, code, "Broker response did not confirm the requested stop value.");
      return;
   }
   if(action == "MODIFY_TARGET" && MathAbs(new_tp - value) > _Point * 2)
   {
      ReportActionResult(action_id, "FAILED", ticket, remaining, 0, new_sl, new_tp, code, "Broker response did not confirm the requested target value.");
      return;
   }
   double closed_volume = (action == "PARTIAL_EXIT" ? MathMax(0.0, current_volume - remaining) : (action == "FULL_EXIT" ? current_volume : 0.0));
   GlobalVariableSet(action_qty_key, closed_volume);
   GlobalVariableSet(action_done_key, (double)TimeCurrent());
   ReportActionResult(action_id, "EXECUTED", ticket, remaining, closed_volume, new_sl, new_tp, code, "IC Markets terminal confirmed the presenter lifecycle action.");
}

void ManageOpenPositions()
{
   if(!IsICMarketsServer()) return;
   for(int i = PositionsTotal() - 1; i >= 0; --i)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || !PositionSelectByTicket(ticket)) continue;
      string symbol = PositionGetString(POSITION_SYMBOL);
      if(symbol != _Symbol || PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      string position_comment = PositionGetString(POSITION_COMMENT);
      if(StringFind(position_comment, "QP ") == 0)
         ReportPositionSnapshot(ticket, StringSubstr(position_comment, 3));
      ENUM_POSITION_TYPE type = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
      double entry = PositionGetDouble(POSITION_PRICE_OPEN);
      double sl = PositionGetDouble(POSITION_SL);
      double tp = PositionGetDouble(POSITION_TP);
      double volume = PositionGetDouble(POSITION_VOLUME);
      if(sl <= 0.0 || tp <= 0.0 || entry <= 0.0) continue;
      string risk_key = PositionGlobalKey("QP_RISK_", ticket);
      if(!GlobalVariableCheck(risk_key)) GlobalVariableSet(risk_key, MathAbs(entry - sl));
      double initial_risk = GlobalVariableGet(risk_key);
      if(initial_risk <= 0.0) continue;
      MqlTick tick;
      if(!SymbolInfoTick(symbol, tick)) continue;
      double profit_distance = (type == POSITION_TYPE_BUY ? tick.bid - entry : entry - tick.ask);
      double r_multiple = profit_distance / initial_risk;
      // One automatic partial exit at the configured R threshold, only if a valid residual lot remains.
      string partial_key = PositionGlobalKey("QP_PARTIAL_", ticket);
      if(r_multiple >= InpPartialExitAtR && !GlobalVariableCheck(partial_key))
      {
         double step = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
         double minimum = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
         double close_volume = MathFloor((volume * InpPartialExitFraction + 1e-10) / step) * step;
         close_volume = NormalizeDouble(close_volume, VolumeDigits(step));
         if(close_volume >= minimum && volume - close_volume >= minimum)
         {
            if(ClosePartialPosition(ticket, close_volume))
               GlobalVariableSet(partial_key, (double)TimeCurrent());
            else
               g_last_status = "Automatic partial exit was not confirmed · " + symbol;
         }
         else GlobalVariableSet(partial_key, (double)TimeCurrent()); // no valid partial size for this broker lot step
      }
      // Tighten to breakeven at 1R, then use a 0.5R ratchet and a 1R trailing distance after 2R.
      if(r_multiple < InpTrailStartR) continue;
      double desired = entry;
      if(r_multiple >= 2.0)
      {
         if(type == POSITION_TYPE_BUY) desired = MathMax(desired, tick.bid - initial_risk * InpTrailAdvanceR);
         else desired = MathMin(desired, tick.ask + initial_risk * InpTrailAdvanceR);
      }
      desired = NormalizeDouble(desired, _Digits);
      bool tightens = (type == POSITION_TYPE_BUY ? desired > sl + _Point * 2 && desired < tick.bid : (sl == 0.0 || (desired < sl - _Point * 2 && desired > tick.ask)));
      if(tightens)
      {
         trade.SetExpertMagicNumber((ulong)InpMagicNumber);
         trade.SetDeviationInPoints(InpDeviationPoints);
         trade.SetTypeFillingBySymbol(symbol);
         bool changed = trade.PositionModify(ticket, desired, tp);
         uint code = trade.ResultRetcode();
         if(!changed || code != TRADE_RETCODE_DONE)
            g_last_status = "Auto trailing stop not confirmed · " + symbol + " · " + trade.ResultRetcodeDescription();
         else
            g_last_status = "Auto trailing stop updated · " + symbol;
      }
   }
}


void ReportPositionSnapshot(const ulong ticket, const string signal_id)
{
   if(!PositionSelectByTicket(ticket)) return;
   string symbol = PositionGetString(POSITION_SYMBOL);
   ENUM_POSITION_TYPE type = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
   MqlTick tick; if(!SymbolInfoTick(symbol, tick)) return;
   double current = (type == POSITION_TYPE_BUY ? tick.bid : tick.ask);
   string direction = (type == POSITION_TYPE_BUY ? "BUY" : "SELL");
   string body = "{\"ticket\":\"" + (string)ticket + "\",\"signal_id\":\"" + signal_id +
      "\",\"symbol\":\"" + symbol + "\",\"direction\":\"" + direction +
      "\",\"volume\":" + DoubleToString(PositionGetDouble(POSITION_VOLUME), 8) +
      ",\"entry_price\":" + DoubleToString(PositionGetDouble(POSITION_PRICE_OPEN), _Digits) +
      ",\"stop_loss\":" + DoubleToString(PositionGetDouble(POSITION_SL), _Digits) +
      ",\"target\":" + DoubleToString(PositionGetDouble(POSITION_TP), _Digits) +
      ",\"current_price\":" + DoubleToString(current, _Digits) +
      ",\"floating_pnl\":" + DoubleToString(PositionGetDouble(POSITION_PROFIT), 2) +
      ",\"account_mode\":\"" + AccountModeText() +
      "\",\"terminal_login\":\"" + (string)AccountInfoInteger(ACCOUNT_LOGIN) +
      "\",\"terminal_server\":\"" + AccountInfoString(ACCOUNT_SERVER) +
      "\",\"account_mode\":\"" + AccountModeText() + "\"}";
   string reply; int code=0;
   if(!HttpRequest("POST", BackendBaseUrl()+"/api/mt5/bridge/position", body, reply, code) || code<200 || code>=300)
      Print("QUANT PILOT: position heartbeat failed HTTP=",code," reply=",reply);
}

void ReportPositionClose(const ulong ticket, const double exit_price)
{
   double remaining=0.0, pnl=0.0, current=exit_price;
   if(PositionSelectByTicket(ticket))
   {
      remaining=PositionGetDouble(POSITION_VOLUME);
      pnl=PositionGetDouble(POSITION_PROFIT);
      current=PositionGetDouble(POSITION_PRICE_CURRENT);
   }
   string body="{\"ticket\":\""+(string)ticket+"\",\"remaining_volume\":"+DoubleToString(remaining,8)+
      ",\"exit_price\":"+DoubleToString(exit_price,_Digits)+
      ",\"current_price\":"+DoubleToString(current,_Digits)+
      ",\"floating_pnl\":"+DoubleToString(pnl,2)+
      ",\"account_mode\":\""+AccountModeText()+
      "\",\"terminal_server\":\""+AccountInfoString(ACCOUNT_SERVER)+"\"}";
   string reply; int code=0;
   if(!HttpRequest("POST", BackendBaseUrl()+"/api/mt5/bridge/position-closed", body, reply, code) || code<200 || code>=300)
      Print("QUANT PILOT: close notification failed HTTP=",code," reply=",reply);
}

void ReconcileAcceptedEntries()
{
   // Recover the receipt after a terminal restart or a failed HTTP callback by reading the broker position comment.
   for(int i = PositionsTotal() - 1; i >= 0; --i)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || !PositionSelectByTicket(ticket)) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      string comment = PositionGetString(POSITION_COMMENT);
      if(StringFind(comment, "QP ") != 0) continue;
      string signal_id = StringSubstr(comment, 3);
      string key = "QP_REPORTED_" + StringSubstr(signal_id, 0, 40);
      if(GlobalVariableCheck(key)) continue;
      double sl = PositionGetDouble(POSITION_SL);
      double tp = PositionGetDouble(POSITION_TP);
      if(sl <= 0.0 || tp <= 0.0) continue;
      ReportResult(signal_id, "EXECUTED", ticket, PositionGetDouble(POSITION_VOLUME),
                   PositionGetDouble(POSITION_PRICE_OPEN), TRADE_RETCODE_DONE,
                   "Position recovered from terminal state; protective SL/TP verified.");
      GlobalVariableSet(key, (double)TimeCurrent());
   }
}

void ProcessSignal(const string &fields[])
{
   if(ArraySize(fields) != 8 || fields[0] != "ENTRY") return;
   string signal_id = fields[1];
   string global_key = "QP_DONE_" + StringSubstr(signal_id, 0, 40);
   if(GlobalVariableCheck(global_key))
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "This signal ID was already processed by this terminal; duplicate blocked.");
      return;
   }
   string symbol = fields[2];
   string direction = fields[3];
   double entry = StringToDouble(fields[4]);
   double stop = StringToDouble(fields[5]);
   double target = StringToDouble(fields[6]);
   string mode = fields[7];
   if(!ModeMatches(mode))
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Dashboard mode does not match the attached IC Markets account mode.");
      return;
   }
   if(symbol != _Symbol)
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Signal symbol must exactly match this chart symbol; no suffix guessing is allowed.");
      return;
   }
   if(DailyLossLimitReached())
   {
      ReportResult(signal_id, "SKIPPED", 0, 0.0, 0.0, 0, "Daily equity loss limit reached; new trades are paused.");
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
   GlobalVariableSet(global_key, (double)TimeCurrent()); // consume ID before network/trade submission
   trade.SetExpertMagicNumber((ulong)InpMagicNumber);
   trade.SetDeviationInPoints(InpDeviationPoints);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetAsyncMode(false);
   bool sent = (direction == "BUY" ? trade.Buy(volume, _Symbol, 0.0, stop, target, "QP " + signal_id)
                                    : trade.Sell(volume, _Symbol, 0.0, stop, target, "QP " + signal_id));
   uint retcode = trade.ResultRetcode();
   if(!sent || (retcode != TRADE_RETCODE_DONE && retcode != TRADE_RETCODE_DONE_PARTIAL && retcode != TRADE_RETCODE_PLACED))
   {
      ReportResult(signal_id, "FAILED", 0, volume, 0.0, retcode, trade.ResultRetcodeDescription());
      return;
   }
   if(retcode == TRADE_RETCODE_PLACED)
   {
      ReportResult(signal_id, "PLACED", trade.ResultOrder(), volume, 0.0, retcode, "Broker accepted order; position fill will be reconciled from the terminal.");
      g_last_status = "Order accepted · awaiting fill confirmation · " + signal_id;
      return;
   }
   ulong position_ticket = 0;
   if(!VerifyProtectiveStops(position_ticket))
   {
      ReportResult(signal_id, "FAILED", 0, volume, trade.ResultPrice(), retcode,
                   "Entry was accepted but no verified protected position was found; emergency close was attempted.");
      return;
   }
   double fill_price = PositionGetDouble(POSITION_PRICE_OPEN);
   double filled_volume = PositionGetDouble(POSITION_VOLUME);
   GlobalVariableSet(PositionGlobalKey("QP_RISK_", position_ticket), MathAbs(fill_price - stop));
   ReportResult(signal_id, "EXECUTED", position_ticket, filled_volume, fill_price, retcode,
                "IC Markets position opened automatically and broker-confirmed protective SL/TP is present.");
   GlobalVariableSet("QP_REPORTED_" + StringSubstr(signal_id, 0, 40), (double)TimeCurrent());
   g_last_status = "Automatic position opened · " + mode + " · " + symbol;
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
   string actual_mode = AccountModeText();
   if(actual_mode != "DEMO" && actual_mode != "REAL")
   {
      g_last_status = "Unsupported MT5 account mode";
      g_busy = false;
      return;
   }
   if(actual_mode == "REAL" && !InpAllowRealAccounts)
   {
      g_last_status = "Enable InpAllowRealAccounts and select LIVE in dashboard to use the Real account";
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
      "&account_mode=" + UrlEncode(actual_mode) +
      "&terminal_login=" + UrlEncode((string)AccountInfoInteger(ACCOUNT_LOGIN)) +
      "&terminal_server=" + UrlEncode(AccountInfoString(ACCOUNT_SERVER));
   string response; int code = 0;
   if(!HttpRequest("GET", url, "", response, code)) { g_busy = false; return; }
   response = Trim(response);
   if(code == 423 || StringFind(response, "LOCKED|") == 0)
   {
      g_last_status = "Bridge rejected account mode/server";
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
      g_last_status = "Connected · auto execution waiting for validated presenter command";
      g_busy = false;
      return;
   }
   string fields[];
   ushort separator = StringGetCharacter("|", 0);
   int count = StringSplit(response, separator, fields);
   if(count > 0 && fields[0] == "ENTRY") ProcessSignal(fields);
   else if(count > 0 && fields[0] == "ACTION") ProcessAction(fields);
   else g_last_status = "Invalid automatic instruction payload";
   g_busy = false;
}

int OnInit()
{
   string backend = BackendBaseUrl();
   if((StringFind(backend, "http://") != 0 && StringFind(backend, "https://") != 0) ||
      InpPollSeconds < 1 || InpPollSeconds > 30 || InpRiskPercent <= 0.0 || InpRiskPercent > 1.0 ||
      InpMaxDailyLossPercent < 0.0 || InpMaxDailyLossPercent > 10.0 ||
      InpMaxEntryDeviationPct < 0.0 || InpMaxEntryDeviationPct > 5.0 ||
      InpMaxSpreadPoints < 0.0 || InpMaxPositionsForMagic < 1 || InpMaxPositionsForMagic > 10 ||
      InpTrailStartR <= 0.0 || InpTrailAdvanceR <= 0.0 || InpPartialExitAtR <= 0.0 ||
      InpPartialExitFraction <= 0.0 || InpPartialExitFraction >= 1.0)
      return INIT_PARAMETERS_INCORRECT;
   trade.SetExpertMagicNumber((ulong)InpMagicNumber);
   EventSetTimer(InpPollSeconds);
   Comment("QUANT PILOT IC Markets MT5 bridge\nAccount: ", AccountModeText(), "\n", g_last_status);
   Print("QUANT PILOT automatic bridge loaded. Attach to the exact IC Markets symbol chart; dashboard mode must match terminal account.");
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   Comment("");
}

void OnTimer()
{
   ManageOpenPositions();
   ReconcileAcceptedEntries();
   PollBackend();
   Comment("QUANT PILOT IC Markets MT5 bridge\nAccount: ", AccountModeText(),
           "\nSymbol: ", _Symbol, "\n", g_last_status,
           "\nDaily loss limit: ", DoubleToString(InpMaxDailyLossPercent, 2), "%",
           "\nAutomatic trailing + partial/full exit: ON");
}

void OnTradeTransaction(const MqlTradeTransaction &trans, const MqlTradeRequest &request, const MqlTradeResult &result)
{
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD || trans.deal == 0) return;
   if(!HistoryDealSelect(trans.deal)) return;
   long magic = (long)HistoryDealGetInteger(trans.deal, DEAL_MAGIC);
   if(magic != InpMagicNumber) return;
   ENUM_DEAL_ENTRY entry_type = (ENUM_DEAL_ENTRY)HistoryDealGetInteger(trans.deal, DEAL_ENTRY);
   if(entry_type != DEAL_ENTRY_OUT && entry_type != DEAL_ENTRY_OUT_BY && entry_type != DEAL_ENTRY_INOUT) return;
   ulong ticket = trans.position;
   if(ticket == 0) return;
   double exit_price = HistoryDealGetDouble(trans.deal, DEAL_PRICE);
   ReportPositionClose(ticket, exit_price);
}

void OnTick()
{
   // The timer performs bounded HTTP polling. No per-tick server traffic.
}
