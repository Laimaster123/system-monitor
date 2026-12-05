using System;
using System.Collections.Generic;
using System.Text;
using System.Web.Script.Serialization;
using LibreHardwareMonitor.Hardware;

internal static class Program
{
    private static void Main()
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        var readings = new List<object>();
        var computer = new Computer { IsCpuEnabled = true, IsGpuEnabled = true };
        try
        {
            computer.Open();
            foreach (var device in computer.Hardware)
            {
                var temperature = ReadTemperature(device, null);
                if (temperature.HasValue)
                {
                    readings.Add(new
                    {
                        id = device.Identifier.ToString(),
                        name = device.Name,
                        type = device.HardwareType.ToString(),
                        value = temperature.Value
                    });
                }
            }
        }
        finally
        {
            computer.Close();
        }
        Console.WriteLine(new JavaScriptSerializer().Serialize(readings));
    }

    // У устройства могут быть датчики на нескольких дочерних узлах.
    private static float? ReadTemperature(IHardware device, float? maximum)
    {
        device.Update();
        foreach (var sensor in device.Sensors)
        {
            if (sensor.SensorType != SensorType.Temperature || !sensor.Value.HasValue)
                continue;
            float value = sensor.Value.Value;
            if (!float.IsNaN(value) && !float.IsInfinity(value) &&
                (!maximum.HasValue || value > maximum.Value))
                maximum = value;
        }
        foreach (var child in device.SubHardware)
            maximum = ReadTemperature(child, maximum);
        return maximum;
    }
}
