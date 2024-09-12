using Avalonia;
using Serilog;
using System;

namespace EXACTLY
{
    internal sealed class Program
    {
        // Initialization code. Don't use any Avalonia, third-party APIs or any
        // SynchronizationContext-reliant code before AppMain is called: things aren't initialized
        // yet and stuff might break.
        [STAThread]
        public static void Main(string[] args)
        {
            // Configure Serilog
            Log.Logger = new LoggerConfiguration()
                .MinimumLevel.Debug()
                .WriteTo.Console() // Log to console
                .WriteTo.File("logs/log.txt", rollingInterval: RollingInterval.Day) // Log to a file with daily rolling
                .CreateLogger();

            try
            {
                Log.Information("Starting Avalonia application");

                // Start the Avalonia application with Serilog integrated
                BuildAvaloniaApp().StartWithClassicDesktopLifetime(args);
            }
            catch (Exception ex)
            {
                Log.Fatal(ex, "Application start-up failed");
            }
            finally
            {
                // Ensure the log is properly flushed on application exit
                Log.CloseAndFlush();
            }
        }


        // Avalonia configuration, don't remove; also used by visual designer.
        public static AppBuilder BuildAvaloniaApp()
            => AppBuilder.Configure<App>()
                .UsePlatformDetect()
                .WithInterFont()
                .LogToTrace();  // Continue logging Avalonia events to trace
    }
}
