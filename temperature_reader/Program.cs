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
                var reading = new TemperatureReading();
                ReadTemperature(device, device.HardwareType == HardwareType.Cpu, reading);
                if (reading.Value.HasValue)
                {
                    readings.Add(new
                    {
                        id = device.Identifier.ToString(),
                        name = device.Name,
                        type = device.HardwareType.ToString(),
                        value = reading.Value.Value,
                        temperature_kind = reading.Kind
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
    private static void ReadTemperature(IHardware device, bool isCpu, TemperatureReading reading)
    {
        device.Update();
        foreach (var sensor in device.Sensors)
        {
            if (sensor.SensorType != SensorType.Temperature || !sensor.Value.HasValue)
                continue;
            float value = sensor.Value.Value;
            if (value == 0 || float.IsNaN(value) || float.IsInfinity(value))
                continue;
            string kind = GetKind(sensor.Name, isCpu);
            int priority = GetPriority(kind);
            if (priority >= 0 && (priority > reading.Priority ||
                (priority == reading.Priority && value > reading.Value.GetValueOrDefault())))
            {
                reading.Kind = kind;
                reading.Value = value;
                reading.Priority = priority;
            }
        }
        foreach (var child in device.SubHardware)
            ReadTemperature(child, isCpu, reading);
    }

    private static string GetKind(string name, bool isCpu)
    {
        if (isCpu)
        {
            if (name == "CPU Package" || name == "Core (Tctl/Tdie)" || name == "Core (Tdie)")
                return "cpu_package";
            return "cpu";
        }

        switch (name)
        {
            case "GPU":
            case "GPU Core": return "core";
            case "GPU Package": return "package";
            case "GPU Hot Spot": return "hotspot";
            case "GPU VR SoC": return "soc_vr";
            default: return "";
        }
    }

    private static int GetPriority(string kind)
    {
        switch (kind)
        {
            case "cpu_package":
            case "core": return 4;
            case "package": return 3;
            case "hotspot": return 2;
            case "soc_vr": return 1;
            case "cpu": return 0;
            default: return -1;
        }
    }

    private class TemperatureReading
    {
        public float? Value;
        public string Kind;
        public int Priority = -1;
    }
}
