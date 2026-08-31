using System.Globalization;
using System.Windows;
using SenseCAP_Weather.Models;

namespace SenseCAP_Weather.Views;

/// <summary>The 24-hour breakdown sheet for one day — see DayHourlyForecastWindow.xaml's doc comment.</summary>
public partial class DayHourlyForecastWindow : Window
{
    /// <param name="day">The day this window is showing an hourly breakdown for.</param>
    /// <param name="hours">The hourly periods that fall on <paramref name="day"/>'s calendar date.</param>
    /// <param name="aqiForecast">AQI figures used to annotate each hour card, when available.</param>
    public DayHourlyForecastWindow(DailyForecastPeriod day, IReadOnlyList<HourlyForecastPeriod> hours, AQIForecast aqiForecast)
    {
        InitializeComponent();

        var today = DateTime.Today;
        var localDate = day.Date.ToLocalTime().Date;
        var dayLabel = localDate == today ? "Today"
            : localDate == today.AddDays(1) ? "Tomorrow"
            : day.Date.ToLocalTime().ToString("dddd, MMMM d", CultureInfo.CurrentCulture);
        Title = dayLabel;
        TitleText.Text = dayLabel;

        foreach (var hour in hours)
        {
            var card = new HourForecastCard { Margin = new Thickness(5) };
            card.Set(hour, aqiForecast.NearestHourlyAqi(hour.Time));
            CardsPanel.Children.Add(card);
        }
    }

    private void DoneButton_Click(object sender, RoutedEventArgs e) => Close();
}
