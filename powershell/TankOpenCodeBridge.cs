using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace TankOpenCode
{
    /// <summary>
    /// Local HTTP proxy that forwards HTTP CONNECT and absolute-form HTTP
    /// requests through an HTTP or SOCKS5 upstream proxy.
    /// </summary>
    public sealed class ProxyBridge : IDisposable
    {
        private readonly string kind;
        private readonly string proxyHost;
        private readonly int proxyPort;
        private readonly string username;
        private readonly string password;
        private TcpListener listener;
        private Task acceptTask;
        private volatile bool stopping;

        public int Port { get; private set; }

        public ProxyBridge(string proxyKind, string host, int port, string user, string secret)
        {
            kind = (proxyKind ?? "").ToLowerInvariant();
            proxyHost = host;
            proxyPort = port;
            username = user;
            password = secret;
        }

        public int Start()
        {
            if (listener != null) throw new InvalidOperationException("Bridge already started");
            listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start(64);
            Port = ((IPEndPoint)listener.LocalEndpoint).Port;
            acceptTask = Task.Run((Func<Task>)AcceptLoopAsync);
            return Port;
        }

        private async Task AcceptLoopAsync()
        {
            while (!stopping)
            {
                TcpClient client = null;
                try
                {
                    client = await listener.AcceptTcpClientAsync().ConfigureAwait(false);
                    client.NoDelay = true;
                    TcpClient accepted = client;
                    // Keep the task assignment explicit. Windows PowerShell's
                    // Add-Type compiler can treat CS4014 as an error when a
                    // Task-returning async handler is intentionally started
                    // without awaiting it (the accept loop must stay free to
                    // accept concurrent proxy connections).
                    Task handlerTask = Task.Run(() => HandleClientAsync(accepted));
                    GC.KeepAlive(handlerTask);
                }
                catch (ObjectDisposedException) { break; }
                catch (SocketException) { if (stopping) break; }
                catch
                {
                    if (client != null) client.Close();
                }
            }
        }

        private async Task HandleClientAsync(TcpClient client)
        {
            TcpClient upstream = null;
            string errorMessage = null;
            try
            {
                try
                {
                    string header = await ReadHeaderAsync(client.GetStream()).ConfigureAwait(false);
                    if (header == null) return;
                    string[] lines = header.Split(new string[] { "\r\n" }, StringSplitOptions.None);
                    if (lines.Length == 0) return;
                    string[] first = lines[0].Split(new char[] { ' ' }, 3);
                    if (first.Length != 3 || !first[2].StartsWith("HTTP/", StringComparison.OrdinalIgnoreCase))
                    {
                        await RespondAsync(client.GetStream(), 400, "Bad Request").ConfigureAwait(false);
                        return;
                    }

                    string method = first[0].ToUpperInvariant();
                    if (method == "CONNECT")
                    {
                        string host;
                        int port;
                        if (!TryParseAuthority(first[1], out host, out port))
                        {
                            await RespondAsync(client.GetStream(), 400, "Bad Request").ConfigureAwait(false);
                            return;
                        }
                        upstream = await OpenTunnelAsync(host, port).ConfigureAwait(false);
                        byte[] ok = Encoding.ASCII.GetBytes(
                            "HTTP/1.1 200 Connection Established\r\nProxy-Agent: tankopencode/1.1\r\n\r\n");
                        await client.GetStream().WriteAsync(ok, 0, ok.Length).ConfigureAwait(false);
                        await RelayAsync(client, upstream).ConfigureAwait(false);
                        upstream = null;
                        return;
                    }

                    Uri target;
                    if (!Uri.TryCreate(first[1], UriKind.Absolute, out target) ||
                        !String.Equals(target.Scheme, "http", StringComparison.OrdinalIgnoreCase) ||
                        String.IsNullOrEmpty(target.Host))
                    {
                        await RespondAsync(client.GetStream(), 400, "Bad Request").ConfigureAwait(false);
                        return;
                    }

                    int targetPort = target.IsDefaultPort ? 80 : target.Port;
                    if (kind == "http")
                    {
                        upstream = await OpenAbsoluteHttpAsync(
                            lines, first, target).ConfigureAwait(false);
                    }
                    else
                    {
                        upstream = await OpenSocksHttpAsync(lines, first, target, targetPort).ConfigureAwait(false);
                    }
                    if (upstream != null)
                    {
                        await RelayAsync(client, upstream).ConfigureAwait(false);
                        upstream = null;
                    }
                }
                catch (ProxyException ex)
                {
                    errorMessage = ex.Message;
                }
                catch (Exception)
                {
                    errorMessage = "Bad Gateway";
                }

                // C# 5 (the compiler used by Windows PowerShell 5.1) does not
                // allow await inside a catch clause. Save the error in catch,
                // then send the response here instead.
                if (errorMessage != null)
                {
                    try { await RespondAsync(client.GetStream(), 502, errorMessage).ConfigureAwait(false); }
                    catch { }
                }
            }
            finally
            {
                if (upstream != null) upstream.Close();
                client.Close();
            }
        }

        private async Task<TcpClient> OpenSocksHttpAsync(
            string[] lines, string[] request, Uri target, int targetPort)
        {
            TcpClient upstream = await OpenTunnelAsync(target.Host, targetPort).ConfigureAwait(false);
            try
            {
                string path = String.IsNullOrEmpty(target.PathAndQuery) ? "/" : target.PathAndQuery;
                StringBuilder output = new StringBuilder();
                output.Append(request[0]).Append(' ').Append(path).Append(' ')
                    .Append(request[2]).Append("\r\n");
                bool hasHost = false;
                for (int i = 1; i < lines.Length; i++)
                {
                    string line = lines[i];
                    if (String.IsNullOrEmpty(line)) continue;
                    int colon = line.IndexOf(':');
                    if (colon <= 0) continue;
                    string name = line.Substring(0, colon).Trim();
                    string lower = name.ToLowerInvariant();
                    if (lower == "proxy-authorization" || lower == "proxy-connection" || lower == "connection")
                        continue;
                    if (lower == "host") hasHost = true;
                    output.Append(name).Append(": ").Append(line.Substring(colon + 1).Trim()).Append("\r\n");
                }
                if (!hasHost) output.Append("Host: ").Append(target.Authority).Append("\r\n");
                output.Append("Connection: close\r\n\r\n");
                byte[] bytes = Encoding.GetEncoding("ISO-8859-1").GetBytes(output.ToString());
                await upstream.GetStream().WriteAsync(bytes, 0, bytes.Length).ConfigureAwait(false);
                return upstream;
            }
            catch
            {
                upstream.Close();
                throw;
            }
        }

        private async Task<TcpClient> OpenAbsoluteHttpAsync(
            string[] lines, string[] request, Uri target)
        {
            TcpClient upstream = new TcpClient();
            try
            {
                await upstream.ConnectAsync(proxyHost, proxyPort).ConfigureAwait(false);
                string absoluteTarget = target.GetLeftPart(UriPartial.Path);
                if (!String.IsNullOrEmpty(target.Query)) absoluteTarget += target.Query;
                StringBuilder output = new StringBuilder();
                output.Append(request[0]).Append(' ').Append(absoluteTarget).Append(' ')
                    .Append(request[2]).Append("\r\n");
                bool hasHost = false;
                for (int i = 1; i < lines.Length; i++)
                {
                    string line = lines[i];
                    if (String.IsNullOrEmpty(line)) continue;
                    int colon = line.IndexOf(':');
                    if (colon <= 0) continue;
                    string name = line.Substring(0, colon).Trim();
                    string lower = name.ToLowerInvariant();
                    if (lower == "proxy-authorization" || lower == "proxy-connection" || lower == "connection")
                        continue;
                    if (lower == "host") hasHost = true;
                    output.Append(name).Append(": ").Append(line.Substring(colon + 1).Trim()).Append("\r\n");
                }
                if (!hasHost) output.Append("Host: ").Append(target.Authority).Append("\r\n");
                if (!String.IsNullOrEmpty(username))
                {
                    string token = Convert.ToBase64String(Encoding.UTF8.GetBytes(username + ":" + (password ?? "")));
                    output.Append("Proxy-Authorization: Basic ").Append(token).Append("\r\n");
                }
                output.Append("Connection: close\r\n\r\n");
                byte[] bytes = Encoding.GetEncoding("ISO-8859-1").GetBytes(output.ToString());
                await upstream.GetStream().WriteAsync(bytes, 0, bytes.Length).ConfigureAwait(false);
                return upstream;
            }
            catch (Exception ex)
            {
                upstream.Close();
                throw new ProxyException("Cannot reach HTTP proxy: " + ex.Message);
            }
        }

        private async Task<TcpClient> OpenTunnelAsync(string targetHost, int targetPort)
        {
            TcpClient upstream = new TcpClient();
            try
            {
                await upstream.ConnectAsync(proxyHost, proxyPort).ConfigureAwait(false);
                if (kind == "socks5")
                    await Socks5ConnectAsync(upstream.GetStream(), targetHost, targetPort).ConfigureAwait(false);
                else
                    await HttpConnectAsync(upstream.GetStream(), targetHost, targetPort).ConfigureAwait(false);
                return upstream;
            }
            catch
            {
                upstream.Close();
                throw;
            }
        }

        private async Task Socks5ConnectAsync(NetworkStream stream, string host, int port)
        {
            bool auth = !String.IsNullOrEmpty(username);
            byte[] greeting = auth
                ? new byte[] { 5, 2, 0, 2 }
                : new byte[] { 5, 1, 0 };
            await stream.WriteAsync(greeting, 0, greeting.Length).ConfigureAwait(false);
            byte[] response = await ReadExactAsync(stream, 2).ConfigureAwait(false);
            if (response[0] != 5 || response[1] == 255)
                throw new ProxyException("SOCKS5 proxy rejected authentication methods");
            if (response[1] == 2)
            {
                if (!auth) throw new ProxyException("SOCKS5 proxy requires authentication");
                byte[] user = Encoding.UTF8.GetBytes(username);
                byte[] pass = Encoding.UTF8.GetBytes(password ?? "");
                if (user.Length > 255 || pass.Length > 255)
                    throw new ProxyException("SOCKS5 credentials are too long");
                using (MemoryStream message = new MemoryStream())
                {
                    message.WriteByte(1); message.WriteByte((byte)user.Length);
                    message.Write(user, 0, user.Length); message.WriteByte((byte)pass.Length);
                    message.Write(pass, 0, pass.Length);
                    byte[] bytes = message.ToArray();
                    await stream.WriteAsync(bytes, 0, bytes.Length).ConfigureAwait(false);
                }
                response = await ReadExactAsync(stream, 2).ConfigureAwait(false);
                if (response[0] != 1 || response[1] != 0)
                    throw new ProxyException("SOCKS5 proxy rejected the username/password");
            }
            else if (response[1] != 0)
                throw new ProxyException("SOCKS5 proxy selected an unsupported authentication method");

            using (MemoryStream request = new MemoryStream())
            {
                request.WriteByte(5); request.WriteByte(1); request.WriteByte(0);
                IPAddress address;
                if (IPAddress.TryParse(host, out address))
                {
                    byte[] raw = address.GetAddressBytes();
                    request.WriteByte(address.AddressFamily == AddressFamily.InterNetwork ? (byte)1 : (byte)4);
                    request.Write(raw, 0, raw.Length);
                }
                else
                {
                    byte[] name = Encoding.UTF8.GetBytes(host);
                    if (name.Length > 255) throw new ProxyException("Target host name is too long");
                    request.WriteByte(3); request.WriteByte((byte)name.Length);
                    request.Write(name, 0, name.Length);
                }
                request.WriteByte((byte)((port >> 8) & 255)); request.WriteByte((byte)(port & 255));
                byte[] bytes = request.ToArray();
                await stream.WriteAsync(bytes, 0, bytes.Length).ConfigureAwait(false);
            }

            response = await ReadExactAsync(stream, 4).ConfigureAwait(false);
            if (response[0] != 5 || response[1] != 0)
                throw new ProxyException("SOCKS5 proxy could not connect (reply " + response[1] + ")");
            int addressLength;
            if (response[3] == 1) addressLength = 4;
            else if (response[3] == 4) addressLength = 16;
            else if (response[3] == 3)
            {
                byte[] length = await ReadExactAsync(stream, 1).ConfigureAwait(false);
                addressLength = length[0];
            }
            else throw new ProxyException("SOCKS5 proxy returned an invalid address type");
            await ReadExactAsync(stream, addressLength + 2).ConfigureAwait(false);
        }

        private async Task HttpConnectAsync(NetworkStream stream, string host, int port)
        {
            string authority = FormatAuthority(host, port);
            StringBuilder request = new StringBuilder();
            request.Append("CONNECT ").Append(authority).Append(" HTTP/1.1\r\nHost: ")
                .Append(authority).Append("\r\nProxy-Connection: Keep-Alive\r\n");
            if (!String.IsNullOrEmpty(username))
            {
                string token = Convert.ToBase64String(Encoding.UTF8.GetBytes(username + ":" + (password ?? "")));
                request.Append("Proxy-Authorization: Basic ").Append(token).Append("\r\n");
            }
            request.Append("\r\n");
            byte[] bytes = Encoding.ASCII.GetBytes(request.ToString());
            await stream.WriteAsync(bytes, 0, bytes.Length).ConfigureAwait(false);
            string response = await ReadHeaderAsync(stream).ConfigureAwait(false);
            if (response == null) throw new ProxyException("HTTP proxy closed the connection");
            string status = response.Split(new string[] { "\r\n" }, StringSplitOptions.None)[0];
            string[] parts = status.Split(new char[] { ' ' }, 3);
            if (parts.Length < 2 || !parts[0].StartsWith("HTTP/", StringComparison.OrdinalIgnoreCase))
                throw new ProxyException("Invalid response from HTTP proxy");
            int code;
            if (!Int32.TryParse(parts[1], out code)) throw new ProxyException("Invalid HTTP proxy status");
            if (code == 407) throw new ProxyException("HTTP proxy requires authentication (407)");
            if (code != 200) throw new ProxyException("HTTP proxy refused CONNECT: " + status);
        }

        private static async Task RelayAsync(TcpClient client, TcpClient upstream)
        {
            NetworkStream left = client.GetStream();
            NetworkStream right = upstream.GetStream();
            Task toUpstream = CopyAsync(left, right, upstream);
            Task toClient = CopyAsync(right, left, client);
            Task all = Task.WhenAll(toUpstream, toClient);
            await Task.WhenAny(all, Task.Delay(TimeSpan.FromMinutes(2))).ConfigureAwait(false);
            client.Close(); upstream.Close();
            try { await all.ConfigureAwait(false); } catch { }
        }

        private static async Task CopyAsync(NetworkStream source, NetworkStream destination, TcpClient destinationClient)
        {
            try
            {
                await source.CopyToAsync(destination).ConfigureAwait(false);
                try { destinationClient.Client.Shutdown(SocketShutdown.Send); } catch { }
            }
            catch { }
        }

        private static async Task<byte[]> ReadExactAsync(NetworkStream stream, int count)
        {
            byte[] bytes = new byte[count];
            int offset = 0;
            while (offset < count)
            {
                int read = await stream.ReadAsync(bytes, offset, count - offset).ConfigureAwait(false);
                if (read <= 0) throw new ProxyException("Unexpected end of proxy response");
                offset += read;
            }
            return bytes;
        }

        private static async Task<string> ReadHeaderAsync(NetworkStream stream)
        {
            using (MemoryStream buffer = new MemoryStream())
            {
                byte[] one = new byte[1];
                while (buffer.Length < 65536)
                {
                    int read = await stream.ReadAsync(one, 0, 1).ConfigureAwait(false);
                    if (read <= 0) return buffer.Length == 0 ? null : Encoding.GetEncoding("ISO-8859-1").GetString(buffer.ToArray());
                    buffer.WriteByte(one[0]);
                    byte[] current = buffer.GetBuffer();
                    long n = buffer.Length;
                    if (n >= 4 && current[n - 4] == 13 && current[n - 3] == 10 &&
                        current[n - 2] == 13 && current[n - 1] == 10)
                        return Encoding.GetEncoding("ISO-8859-1").GetString(buffer.ToArray());
                }
            }
            throw new ProxyException("HTTP headers are too large");
        }

        private static bool TryParseAuthority(string text, out string host, out int port)
        {
            host = null; port = 0;
            if (String.IsNullOrWhiteSpace(text)) return false;
            string portText;
            if (text.StartsWith("[", StringComparison.Ordinal))
            {
                int end = text.IndexOf(']');
                if (end < 0 || end + 1 >= text.Length || text[end + 1] != ':') return false;
                host = text.Substring(1, end - 1); portText = text.Substring(end + 2);
            }
            else
            {
                int colon = text.LastIndexOf(':');
                if (colon <= 0) return false;
                host = text.Substring(0, colon); portText = text.Substring(colon + 1);
            }
            return Int32.TryParse(portText, out port) && port >= 1 && port <= 65535;
        }

        private static string FormatAuthority(string host, int port)
        {
            return host.IndexOf(':') >= 0 ? "[" + host + "]:" + port : host + ":" + port;
        }

        private static async Task RespondAsync(NetworkStream stream, int code, string message)
        {
            byte[] body = Encoding.UTF8.GetBytes(code + " " + message + "\n");
            string header = "HTTP/1.1 " + code + " " + message + "\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: " + body.Length + "\r\nConnection: close\r\n\r\n";
            byte[] prefix = Encoding.ASCII.GetBytes(header);
            await stream.WriteAsync(prefix, 0, prefix.Length).ConfigureAwait(false);
            await stream.WriteAsync(body, 0, body.Length).ConfigureAwait(false);
        }

        public void Stop()
        {
            stopping = true;
            if (listener != null)
            {
                try { listener.Stop(); } catch { }
                listener = null;
            }
            if (acceptTask != null)
            {
                try { acceptTask.Wait(2000); } catch { }
                acceptTask = null;
            }
        }

        public void Dispose() { Stop(); }
    }

    public sealed class ProxyException : Exception
    {
        public ProxyException(string message) : base(message) { }
    }
}
